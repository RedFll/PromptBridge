import copy
import json
import unittest
from unittest.mock import patch, Mock

import comfy_api as comfy
import PromptEngineer as cli

CONFIG = {'checkpoint': 'test.safetensors', 'lm_model': 'test', 'lm_url': 'http://localhost:1234',
          'comfy_url': 'http://localhost:8188', 'width': 1792, 'height': 1008}
CHAR = {'name': 'Hero', 'aliases': ['hero'], 'triggers': ['hero_tag'], 'lora_file': 'hero.safetensors'}
STYLE = {'name': 'Style', 'aliases': ['style'], 'triggers': ['style_tag'], 'lora_file': 'style.safetensors'}
REGISTRY = {'characters': [CHAR], 'styles': [STYLE]}


def response(data):
    r = Mock(ok=True)
    r.json.return_value = data
    return r


class WorkflowTests(unittest.TestCase):
    def test_all_lora_combinations(self):
        for found, expected in (([], '15'), ([CHAR], '20'), ([STYLE], '27'), ([CHAR, STYLE], '20')):
            with self.subTest(found=found):
                w = comfy.build_workflow('forest', 'blur', found, REGISTRY, CONFIG)
                self.assertEqual(w['12']['inputs']['model'], [expected, 0])
                self.assertEqual(w['10']['inputs']['clip'], [expected, 1])
                self.assertEqual(w['11']['inputs']['clip'], [expected, 1])
                self.assertEqual(w['13']['inputs'], {'width': 1792, 'height': 1008, 'batch_size': 1})
                self.assertEqual(w['10']['inputs']['text'], 'forest')
                self.assertEqual('20' in w, CHAR in found)
                self.assertEqual('27' in w, STYLE in found)
                if found == [CHAR, STYLE]:
                    self.assertEqual(w['20']['inputs']['model'], ['27', 0])

    def test_unique_seeds_and_queue(self):
        sent = []
        def post(url, json, timeout):
            sent.append(copy.deepcopy(json['prompt']))
            return response({'prompt_id': str(len(sent))})
        with patch.object(comfy, 'validate_models'), patch.object(comfy.requests, 'post', side_effect=post):
            ids = comfy.generate_image('forest', 'blur', [CHAR], REGISTRY, 4, CONFIG)
        self.assertEqual(ids, ['1', '2', '3', '4'])
        self.assertEqual(len({w['12']['inputs']['seed'] for w in sent}), 4)
        self.assertTrue(all(w['13']['inputs']['batch_size'] == 1 for w in sent))

    def test_missing_lora(self):
        w = comfy.build_workflow('', '', [CHAR], REGISTRY, CONFIG)
        def get(url, timeout):
            if url.endswith('CheckpointLoaderSimple'):
                node, key, values = 'CheckpointLoaderSimple', 'ckpt_name', ['test.safetensors']
            else:
                node, key, values = 'LoraLoader', 'lora_name', []
            return response({node: {'input': {'required': {key: [values]}}}})
        with patch.object(comfy.requests, 'get', side_effect=get):
            with self.assertRaisesRegex(ValueError, 'hero.safetensors'):
                comfy.validate_models(w, CONFIG)

    def test_stop_order(self):
        with patch.object(comfy.requests, 'post', return_value=response({})) as post:
            comfy.stop_generation(CONFIG)
        self.assertTrue(post.call_args_list[0].args[0].endswith('/queue'))
        self.assertTrue(post.call_args_list[1].args[0].endswith('/interrupt'))

    def test_busy_prevents_unload(self):
        with patch.object(comfy.requests, 'get', return_value=response({'queue_running': [], 'queue_pending': [1]})), patch.object(comfy.requests, 'post') as post:
            with self.assertRaisesRegex(RuntimeError, 'busy'):
                comfy.free_memory(CONFIG)
            post.assert_not_called()

    def test_invalid_count(self):
        with self.assertRaises(ValueError):
            comfy.generate_image('', '', [], REGISTRY, 0, CONFIG)


class PromptTests(unittest.TestCase):
    def test_aliases(self):
        self.assertEqual(cli.find_loras('HERO in a forest, style', REGISTRY), [CHAR, STYLE])
        self.assertEqual(cli.find_loras('heroic', REGISTRY), [])

    def test_json_and_trigger_deduplication(self):
        result = {'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps({'positive': 'HERO_TAG, forest', 'negative': 'blur'})}}]}
        with patch.object(cli.requests, 'post', return_value=response(result)):
            self.assertEqual(cli.request_prompts('hero in forest', [CHAR], CONFIG), ('hero_tag, forest', 'blur'))

    def test_truncated_json(self):
        result = {'choices': [{'finish_reason': 'length', 'message': {'content': ''}}]}
        with patch.object(cli.requests, 'post', return_value=response(result)):
            with self.assertRaisesRegex(ValueError, 'token limit'):
                cli.request_prompts('forest', [], CONFIG)

    def test_empty_json(self):
        result = {'choices': [{'finish_reason': 'stop', 'message': {'content': ''}}]}
        with patch.object(cli.requests, 'post', return_value=response(result)):
            with self.assertRaisesRegex(ValueError, 'empty'):
                cli.request_prompts('forest', [], CONFIG)


if __name__ == '__main__':
    unittest.main()
