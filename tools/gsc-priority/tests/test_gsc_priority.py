"""架空のページ集計を使い、欠損・比較・計算根拠を検証する。"""
import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
HEADER='Top pages,Clicks,Impressions,CTR,Position\n'


class PriorityTests(unittest.TestCase):
    def analyze(self,text,previous=None,**options):
        self.assertIsNotNone(importlib.util.find_spec('gsc_priority'),'CSV優先順位ツールは未実装')
        from gsc_priority import analyze
        return analyze(text,previous,**options)

    def test_score_and_numeric_reasons(self):
        result=self.analyze(HEADER+'https://sample.example/a,10,1000,1%,8\n')
        row=result['rows'][0]
        self.assertEqual(row['status'],'candidate')
        self.assertEqual(row['score'],75)
        self.assertEqual(row['score_parts'],{'exposure':30,'ctr_review':30,'rank_review':15,'decline_review':0})
        self.assertIn('1000',' '.join(row['reasons']))
        self.assertIn('1.00%',' '.join(row['reasons']))

    def test_japanese_headers_bom_and_thousands(self):
        row=self.analyze('\ufeff上位のページ,クリック数,表示回数,CTR,掲載順位\nhttps://sample.example/a,10,"1,000",1%,8\n')['rows'][0]
        self.assertEqual(row['current']['impressions'],1000)
        self.assertEqual(row['current']['ctr'],.01)

    def test_missing_and_zero_impressions_are_unknown(self):
        result=self.analyze(HEADER+'https://sample.example/a,,1000,1%,8\nhttps://sample.example/b,0,0,0%,0\nhttps://sample.example/c,1,20,5%,8\n')
        self.assertTrue(all(r['status']=='unknown' and r['score'] is None for r in result['rows']))

    def test_invalid_number_and_inconsistent_ctr_are_unknown(self):
        for values in ['-1,1000,1%,8','NaN,1000,1%,8','10,1000,90%,8','1001,1000,100%,8','1,1000,0.1%,Infinity']:
            with self.subTest(values=values):
                self.assertEqual(self.analyze(HEADER+'https://sample.example/a,'+values+'\n')['rows'][0]['status'],'unknown')

    def test_numeric_ctr_unit_is_explicit(self):
        row=self.analyze(HEADER+'https://sample.example/a,10,1000,1,8\n',ctr_unit='percent')['rows'][0]
        self.assertEqual(row['current']['ctr'],.01)
        self.assertEqual(self.analyze(HEADER+'https://sample.example/a,10,1000,1,8\n')['rows'][0]['status'],'unknown')

    def test_comparison_normalizes_period_and_position_direction(self):
        now=HEADER+'https://sample.example/a,10,1000,1%,8\n'
        old=HEADER+'https://sample.example/a,40,2000,2%,5\n'
        row=self.analyze(now,old,current_days=14,previous_days=28,same_scope=True)['rows'][0]
        self.assertEqual(row['comparison']['clicks_delta'],-30)
        self.assertEqual(row['comparison']['clicks_daily_change_pct'],-50)
        self.assertEqual(row['comparison']['position_change'],3)
        self.assertEqual(row['comparison']['ctr_change_pp'],-1)
        self.assertEqual(row['score'],90)

    def test_unconfirmed_comparison_does_not_invent_changes(self):
        csv=HEADER+'https://sample.example/a,10,1000,1%,8\n'
        row=self.analyze(csv,csv)['rows'][0]
        self.assertIsNone(row['comparison'])
        self.assertIn('比較',' '.join(row['notes']))

    def test_missing_url_in_either_period_is_not_zero(self):
        result=self.analyze(HEADER+'https://sample.example/a,10,1000,1%,8\n',HEADER+'https://sample.example/b,10,1000,1%,8\n',current_days=28,previous_days=28,same_scope=True)
        rows={r['url']:r for r in result['rows']}
        self.assertIsNone(rows['https://sample.example/a']['comparison'])
        self.assertIsNone(rows['https://sample.example/b']['current'])
        self.assertEqual(rows['https://sample.example/b']['status'],'unknown')

    def test_previous_zero_does_not_produce_infinite_percent(self):
        row=self.analyze(HEADER+'https://sample.example/a,10,1000,1%,8\n',HEADER+'https://sample.example/a,0,1000,0%,5\n',current_days=28,previous_days=28,same_scope=True)['rows'][0]
        self.assertIsNone(row['comparison']['clicks_daily_change_pct'])
        self.assertEqual(row['comparison']['clicks_delta'],10)

    def test_duplicate_urls_are_not_averaged_or_double_counted(self):
        csv=HEADER+'https://sample.example/a,10,1000,1%,8\nhttps://sample.example/a,20,1000,2%,4\n'
        row=self.analyze(csv)['rows'][0]
        self.assertEqual(row['status'],'unknown')
        self.assertIn('重複',' '.join(row['reasons']))

    def test_query_export_or_comparison_header_is_rejected_helpfully(self):
        with self.assertRaisesRegex(ValueError,'ページ|URL'):
            self.analyze('Top queries,Clicks,Impressions,CTR,Position\nSEO,10,1000,1%,8\n')

    def test_unsafe_urls_and_spreadsheet_formulas_are_not_executed(self):
        result=self.analyze(HEADER+'=1+1,10,1000,1%,8\n')
        self.assertEqual(result['rows'][0]['status'],'unknown')
        from gsc_priority import export_csv
        output=export_csv(result)
        self.assertIn("'=1+1",output)

    def test_configuration_rejects_nonsensical_thresholds(self):
        for options in [{'min_impressions':0},{'ctr_threshold':2},{'current_days':0},{'previous_days':-1}]:
            with self.subTest(options=options),self.assertRaises(ValueError):self.analyze(HEADER,**options)

    def test_broken_quotes_and_empty_export_are_rejected(self):
        for text in [HEADER+'https://sample.example/a,10,1000,1%,"8\n',HEADER]:
            with self.subTest(text=text),self.assertRaises(ValueError):self.analyze(text)

    def test_invalid_digit_grouping_is_not_silently_repaired(self):
        row=self.analyze(HEADER+'https://sample.example/a,1,"1,00",1%,8\n')['rows'][0]
        self.assertEqual(row['status'],'unknown')

    def test_decline_boundary_uses_unrounded_rate(self):
        old=HEADER+'https://sample.example/a,100000,1000000,10%,2\n'
        for clicks,ctr,points in [(80004,'8.0004%',0),(80000,'8%',15)]:
            with self.subTest(clicks=clicks):
                row=self.analyze(HEADER+f'https://sample.example/a,{clicks},1000000,{ctr},2\n',old,current_days=28,previous_days=28,same_scope=True)['rows'][0]
                self.assertEqual(row['score_parts']['decline_review'],points)
        self.assertEqual(row['comparison']['impressions_delta'],0)

    def test_period_normalization_and_unknown_previous_are_explicit(self):
        now=HEADER+'https://sample.example/a,10,1000,1%,8\n'
        old=HEADER+'https://sample.example/a,20,2000,1%,5\n'
        row=self.analyze(now,old,current_days=14,previous_days=28,same_scope=True)['rows'][0]
        self.assertEqual(row['comparison']['clicks_daily_change_pct'],0)
        self.assertEqual(row['comparison']['impressions_daily_change_pct'],0)
        self.assertEqual(row['comparison']['impressions_delta'],-1000)
        self.assertEqual(row['comparison']['position_change'],3)
        for options in [dict(current_days=14,previous_days=28,same_scope=False),dict(current_days=14,same_scope=True)]:
            self.assertIsNone(self.analyze(now,old,**options)['rows'][0]['comparison'])


if __name__=='__main__':unittest.main()
