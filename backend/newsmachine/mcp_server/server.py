"""NewsMachine MCP server: the tools DeepSeek uses to research the world's press.

The orchestrator connects to it in-process for each run (`mcp.Client(server)`); the same server can be
served over stdio for other MCP clients with `newsmachine mcp --topic <id>`.
"""

from __future__ import annotations

from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from newsmachine.mcp_server.toolkit import ResearchToolkit

INSTRUCTIONS = """Tools for researching how the world's media covers a topic.
Discover with news_search (any country market/language), gdelt_search, read_feeds (curated outlets), web_search.
Read with fetch_article (handles Tor for blocked/foreign sites). Cite evidence ids (E<n>) for every claim.
Use outlet_profile / list_outlets to know who owns a source and how reliable it is."""

CountryCode = Annotated[str, Field(description="ISO 3166 alpha-2 country code, e.g. RU, CN, KP, KR, US")]
Timespan = Literal["12h", "24h", "1d", "2d", "3d", "7d", "14d", "1m"]


def build_server(toolkit: ResearchToolkit) -> MCPServer:
    server = MCPServer(name="newsmachine", instructions=INSTRUCTIONS)

    @server.tool()
    async def gdelt_search(
        query: Annotated[str, Field(description=(
            'GDELT query. Quote phrases ("North Korea"), group alternatives with OR inside parentheses '
            '(missile OR rocket). Terms can be in any language. Avoid very short words.'))],
        country: Annotated[str | None, Field(description="Only outlets from this country (ISO alpha-2).")] = None,
        language: Annotated[str | None, Field(description="Only articles in this language (ISO 639-1, e.g. ru, zh, ko).")] = None,
        timespan: Annotated[Timespan, Field(description="How far back to search.")] = "1d",
        max_records: Annotated[int, Field(ge=5, le=250)] = 75,
    ) -> str:
        """Search worldwide online news (GDELT monitors ~65 languages). Best tool for "what is country X
        saying": filter by source country or language. Returns candidate articles A<n> (headlines only)."""
        return await toolkit.gdelt_search(query, country, language, timespan, max_records)

    @server.tool()
    async def news_search(
        query: Annotated[str, Field(description="News search terms, ideally in the market's language (e.g. Северная Корея for RU).")],
        market: Annotated[str | None, Field(description=(
            "Country market (ISO alpha-2) whose news edition to search, e.g. RU, CN, KR, JP, DE, BR, IN. "
            "Surfaces that country's outlets."))] = None,
        count: Annotated[int, Field(ge=5, le=100)] = 50,
    ) -> str:
        """Search recent news articles in a country's news market. Reliable workhorse for discovery
        in any language; returns candidate articles A<n> with their outlet names."""
        return await toolkit.news_search(query, market, count)

    @server.tool()
    async def read_feeds(
        outlet_ids: Annotated[list[str], Field(description="Registry outlet ids, e.g. [\"tass\", \"xinhua\", \"kcna\"].")],
        keywords: Annotated[list[str] | None, Field(description=(
            "Keep items whose title/summary contains any of these (case-insensitive). Include translations "
            "in the outlet's language. Omit to get everything recent."))] = None,
        since_hours: Annotated[int, Field(ge=1, le=24 * 31)] = 48,
        max_items_per_outlet: Annotated[int, Field(ge=1, le=50)] = 15,
    ) -> str:
        """Read the latest headlines straight from curated outlets' RSS feeds or front pages
        (state media like KCNA, Rodong Sinmun, TASS are reached via Tor automatically)."""
        return await toolkit.read_feeds(outlet_ids, keywords, since_hours, max_items_per_outlet)

    @server.tool()
    async def web_search(
        query: Annotated[str, Field(description="Search query (max 128 chars). Supports site:domain and quotes.")],
        count: Annotated[int, Field(ge=1, le=50)] = 10,
    ) -> str:
        """General web search. Use it for niche angles, official statements, or one outlet's coverage
        (site:domain)."""
        return await toolkit.web_search(query, count)

    @server.tool()
    async def fetch_article(
        url_or_article_id: Annotated[str, Field(description="A candidate id like A123, or a full URL.")],
        route: Annotated[str, Field(description=(
            "auto (direct, falls back to Tor), tor, or tor:<cc> for an exit node in that country (e.g. tor:ru)."))] = "auto",
    ) -> str:
        """Fetch and read an article. Returns its full text (paged) as evidence E<n>, which reports cite."""
        return await toolkit.fetch_article(url_or_article_id, route)

    @server.tool()
    async def get_evidence(
        evidence_id: Annotated[str, Field(description="Evidence id like E12.")],
        offset: Annotated[int, Field(ge=0, description="Character offset to continue reading from.")] = 0,
    ) -> str:
        """Re-read evidence already fetched in this run, or continue a long article from an offset."""
        return await toolkit.get_evidence(evidence_id, offset)

    @server.tool()
    async def find_candidates(
        keywords: Annotated[list[str] | None, Field(description="Match any of these in headlines.")] = None,
        countries: Annotated[list[CountryCode] | None, Field(description="Only outlets from these countries.")] = None,
        limit: Annotated[int, Field(ge=1, le=300)] = 60,
    ) -> str:
        """Look up candidate articles already discovered in this run (no new searching)."""
        return await toolkit.find_candidates(keywords, countries, limit)

    @server.tool()
    async def list_outlets(
        countries: Annotated[list[CountryCode] | None, Field(description="Filter by country.")] = None,
        regions: Annotated[list[str] | None, Field(description=(
            "Filter by region key: north_america, latin_america, western_europe, eastern_europe, "
            "russia_central_asia, middle_east, africa, south_asia, east_asia, southeast_asia, oceania."))] = None,
        ownership: Annotated[list[Literal["public", "state", "private", "nonprofit"]] | None,
                             Field(description="Filter by ownership.")] = None,
    ) -> str:
        """List curated outlets with country, language, ownership and reliability."""
        return await toolkit.list_outlets(countries, regions, ownership)

    @server.tool()
    async def outlet_profile(
        url_or_domain: Annotated[str, Field(description="Article URL or domain.")],
    ) -> str:
        """Who is behind a source: country, ownership (state/public/private), reliability, notes."""
        return await toolkit.outlet_profile(url_or_domain)

    @server.tool()
    async def memory_search(
        days: Annotated[int, Field(ge=1, le=365)] = 14,
        query: Annotated[str | None, Field(description="Optional keyword filter.")] = None,
    ) -> str:
        """Stories and reports already delivered for this topic, to avoid repeating old news."""
        return await toolkit.memory_search(days, query)

    @server.tool()
    async def coverage_status() -> str:
        """How wide the research is so far: countries, outlets, ownership mix, regions still missing."""
        return await toolkit.coverage_status()

    return server
