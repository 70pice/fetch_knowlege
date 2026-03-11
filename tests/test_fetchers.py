import unittest
from datetime import UTC, datetime

from tech_radar.fetchers import _parse_feed
from tech_radar.models import SourceConfig


RSS_SAMPLE = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Sample Feed</title>
    <item>
      <title>Introducing Agent SDK</title>
      <link>https://example.com/post-one</link>
      <description><![CDATA[<p>New SDK with docs and demo.</p>]]></description>
      <pubDate>Tue, 11 Mar 2026 00:00:00 GMT</pubDate>
      <category>AI</category>
    </item>
  </channel>
</rss>
"""

ATOM_SAMPLE = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Sample Atom</title>
  <entry>
    <title>New Research Benchmark</title>
    <link href="https://example.com/paper" rel="alternate" />
    <updated>2026-03-10T12:00:00Z</updated>
    <summary>Technical report with benchmark and code.</summary>
    <category term="research" />
    <author><name>Research Team</name></author>
  </entry>
</feed>
"""


class FeedParsingTests(unittest.TestCase):
    def test_parse_rss_feed_extracts_item(self) -> None:
        source = SourceConfig(
            id="sample-rss",
            name="Sample RSS",
            kind="feed",
            url="https://example.com/feed.xml",
            tier="primary",
            category="ai",
        )

        items = _parse_feed(RSS_SAMPLE, source)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].title, "Introducing Agent SDK")
        self.assertEqual(items[0].url, "https://example.com/post-one")
        self.assertEqual(items[0].published_at, datetime(2026, 3, 11, 0, 0, tzinfo=UTC))

    def test_parse_atom_feed_extracts_entry(self) -> None:
        source = SourceConfig(
            id="sample-atom",
            name="Sample Atom",
            kind="feed",
            url="https://example.com/feed.xml",
            tier="primary",
            category="research",
        )

        items = _parse_feed(ATOM_SAMPLE, source)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].title, "New Research Benchmark")
        self.assertEqual(items[0].author, "Research Team")
        self.assertEqual(items[0].url, "https://example.com/paper")


if __name__ == "__main__":
    unittest.main()
