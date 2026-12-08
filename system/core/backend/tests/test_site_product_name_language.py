"""The card name follows the page language, with the record name as the fallback."""
import unittest

from app.framework.storefront_values import product_name_for_language


class ProductNameLanguageTests(unittest.TestCase):
    def test_english_page_prints_the_secondary_name(self):
        self.assertEqual(product_name_for_language('لابتوب', 'Laptop', 'en'), 'Laptop')

    def test_english_page_falls_back_when_the_secondary_name_is_missing(self):
        self.assertEqual(product_name_for_language('لابتوب', None, 'en'), 'لابتوب')
        self.assertEqual(product_name_for_language('لابتوب', '', 'en'), 'لابتوب')
        self.assertEqual(product_name_for_language('لابتوب', '   ', 'en'), 'لابتوب')

    def test_arabic_page_keeps_the_record_name(self):
        self.assertEqual(product_name_for_language('لابتوب', 'Laptop', 'ar'), 'لابتوب')

    def test_secondary_name_is_trimmed(self):
        self.assertEqual(product_name_for_language('لابتوب', '  Laptop  ', 'en'), 'Laptop')


if __name__ == '__main__':
    unittest.main()
