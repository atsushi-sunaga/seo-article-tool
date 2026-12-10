"""READMEの入力・出力例を別プロセスのCLIでも再現する。"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from gsc_priority import analyze, decode_csv, MAX_ROWS


class ExampleTests(unittest.TestCase):
    def test_input_cannot_be_overwritten_by_cli_output(self):
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'current.csv';source.write_bytes((ROOT/'samples/current.csv').read_bytes())
            before=source.read_bytes()
            result=subprocess.run([sys.executable,'gsc_priority.py',str(source),'--output',str(source)],cwd=ROOT,capture_output=True,text=True)
            self.assertNotEqual(result.returncode,0)
            self.assertEqual(source.read_bytes(),before)

    def test_readme_command_matches_expected_json_and_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            for format in ('json','csv'):
                output=Path(directory)/('result.'+format)
                command=[sys.executable,'gsc_priority.py','samples/current.csv','--previous','samples/previous.csv','--current-days','14','--previous-days','28','--same-scope','--format',format,'--output',str(output)]
                completed=subprocess.run(command,cwd=ROOT,capture_output=True,text=True)
                self.assertEqual(completed.returncode,0,completed.stderr)
                expected=ROOT/'samples'/('expected.json' if format=='json' else 'output.csv')
                self.assertEqual(output.read_bytes(),expected.read_bytes())
                if format=='csv':
                    self.assertFalse(output.read_bytes().startswith(b'\xef\xbb\xbf'))
                    self.assertNotIn(b'\r\n',output.read_bytes())
                if format=='json':self.assertEqual(json.loads(output.read_text())['summary'],{'candidate':3,'monitor':1,'unknown':3})

    def test_cp932_and_unknown_encoding(self):
        self.assertEqual(decode_csv('クリック数'.encode('cp932')),'クリック数')
        with self.assertRaises(ValueError):decode_csv(b'\x81')

    def test_row_and_byte_limits(self):
        with self.assertRaises(ValueError):decode_csv(b' '*(5*1024*1024+1))
        text='Top pages,Clicks,Impressions,CTR,Position\n'+''.join(f'https://sample.example/{i},10,1000,1%,8\n' for i in range(MAX_ROWS+1))
        with self.assertRaises(ValueError):analyze(text)


if __name__=='__main__':unittest.main()
