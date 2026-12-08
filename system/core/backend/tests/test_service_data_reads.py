"""Which pages read business data (data_reads.py).

The gates this rule feeds: a page that reads business data cannot be made public in
synthetic scope, it can be given connected-data access, and a republish that widens its
sources needs a fresh approval. The Help Desk service blocks read the module's website
publication without carrying a binding, so they have to be named here or the gates and
the renderer disagree: the renderer serves the offerings, the gates call the page static.
"""
import unittest

from app.platform.site.data_reads import data_read_sources, has_data_reads


def page(*children):
    return {"id": "n_root1", "type": "section", "settings": {"desktop": {}}, "content": {},
            "children": list(children)}


def column(*children):
    return {"id": "n_col001", "type": "column", "settings": {"desktop": {}}, "content": {},
            "children": list(children)}


def block(node_id, node_type, content=None, **extra):
    node = {"id": node_id, "type": node_type, "settings": {"desktop": {}},
            "content": content if content is not None else {}}
    node.update(extra)
    return node


class DataReadsTest(unittest.TestCase):
    def test_a_static_page_reads_nothing(self):
        tree = page(column(block("n_txt001", "text", {"en": {"html": "<p>hi</p>"}})))
        self.assertFalse(has_data_reads(tree))
        self.assertEqual(data_read_sources(tree), [])

    def test_the_services_catalogue_reads_the_help_desk_catalogue(self):
        tree = page(column(block("n_svc001", "services_catalog")))
        self.assertTrue(has_data_reads(tree))
        self.assertEqual(data_read_sources(tree), ["helpdesk.services"])

    def test_the_request_form_reads_the_same_catalogue(self):
        tree = page(column(block("n_req001", "service_request")))
        self.assertTrue(has_data_reads(tree))
        self.assertEqual(data_read_sources(tree), ["helpdesk.services"])

    def test_both_blocks_on_one_page_name_the_source_once(self):
        tree = page(column(block("n_svc001", "services_catalog")),
                    column(block("n_req001", "service_request")))
        self.assertEqual(data_read_sources(tree), ["helpdesk.services"])

    def test_a_service_block_nested_in_a_card_still_counts(self):
        tree = page(column(block("n_card01", "card", children=[block("n_svc001", "services_catalog")])))
        self.assertTrue(has_data_reads(tree))
        self.assertEqual(data_read_sources(tree), ["helpdesk.services"])

    def test_a_binding_still_names_its_own_source(self):
        tree = page(column(block("n_head01", "heading",
                                 bindings={"content": {"en": {"text": {"module": "inventory",
                                                                      "source": "products"}}}})))
        self.assertTrue(has_data_reads(tree))
        self.assertEqual(data_read_sources(tree), ["inventory.products"])

    def test_both_reads_together_are_sorted(self):
        tree = page(column(block("n_head01", "heading",
                                 bindings={"content": {"en": {"text": {"module": "inventory",
                                                                      "source": "products"}}}})),
                    column(block("n_svc001", "services_catalog")))
        self.assertEqual(data_read_sources(tree), ["helpdesk.services", "inventory.products"])


if __name__ == "__main__":
    unittest.main()
