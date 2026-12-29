"""
Launch the local demonstration server.

    python -m src.app --mode offline
    python -m src.app --mode offline --search synthetic   (synthetic retrieval demo)
    python -m src.app --mode portal
    python -m src.app --mode portal --search live --once
    python -m src.app --mode live --search live --prompt-key --port 8004
    python -m src.app --mode live [--model claude-haiku-5-5]
    python -m src.app --mode live --check-portal --prompt-key --port 8002

The mode is required: there is no default and no fallback from live to
offline.  The server binds to 127.0.0.1 with a single worker so the
in-memory session store stays consistent.
"""

import argparse
import getpass
import logging
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "fixtures" / "products.json"
TOPICS = ROOT / "config" / "topics.json"
GUIDANCE = ROOT / "config" / "guidance.json"
SYNTHETIC = ROOT / "fixtures" / "synthetic"


def load_knowledge(registry, synthetic: bool):
    """Reviewed vocabulary and guidance, plus the synthetic set when asked.

    Returns (vocabulary, guidance, adapter).  The adapter is the synthetic
    one or None. Interactive retrieval is enabled separately in build_service.
    """
    from src.guidance import GuidanceLibrary
    from src.synthetic_search import SyntheticSearchAdapter
    from src.topics import TopicVocabulary

    vocabulary = TopicVocabulary.from_file(TOPICS, registry)
    if synthetic:
        vocabulary = TopicVocabulary.combine(
            registry, vocabulary, TopicVocabulary.from_file(SYNTHETIC / "topics.json", registry))
    guidance = GuidanceLibrary.from_file(GUIDANCE, registry, vocabulary)
    if not synthetic:
        return vocabulary, guidance, None
    guidance = GuidanceLibrary.combine(
        guidance, GuidanceLibrary.from_file(SYNTHETIC / "guidance.json", registry, vocabulary))
    adapter = SyntheticSearchAdapter.from_file(SYNTHETIC / "search.json", registry, vocabulary)
    return vocabulary, guidance, adapter


def prompt_api_key() -> str:
    """Read a temporary developer key without falling back to visible input."""
    if not sys.stdin.isatty():
        raise ValueError("A terminal is required for hidden key entry.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            key = getpass.getpass("Anthropic Developer API key (hidden, this run only): ").strip()
        except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
            raise ValueError("Hidden key entry unavailable or cancelled.") from None
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise ValueError("Enter a non-empty API key without whitespace.")
    return key


def build_service(mode: str, model: str, search: str, *,
                  synthesis_model: str | None = None, links_only: bool = False,
                  check_portal: bool = False, prompt_key: bool = False, once: bool = False):
    from src.extraction import ScriptedExtractor
    from src.opentext import Check, PortalSearch, run_check
    from src.registry import ResourceRegistry
    from src.service import AssistantService, SearchMode

    if mode != "live" and (check_portal or prompt_key):
        raise ValueError("--check-portal and --prompt-key require --mode live.")
    registry = ResourceRegistry.from_fixture(FIXTURE)
    vocabulary, guidance, adapter = load_knowledge(registry, synthetic=search == "synthetic")
    check = None
    if search == "live":
        if mode not in ("portal", "live") or check_portal:
            raise ValueError("Live search requires portal or live mode without --check-portal.")
        adapter = PortalSearch(vocabulary, once=once)
    elif mode == "portal" or check_portal:
        if search != "not_configured":
            raise ValueError("Portal checks cannot be combined with simulated searches.")
        check = run_check()
        if check not in (Check.FOUND, Check.FOUND_173, Check.NO_MATCH, Check.EMPTY):
            raise ValueError(check.value)
        # Informational only: the directory and guidance do not depend on it.
        print(f"My OpenText startup check: {check.value}", file=sys.stderr)
    if mode == "live":
        from src.anthropic_extractor import AnthropicExtractor
        if prompt_key:
            extractor = AnthropicExtractor.from_api_key(prompt_api_key(), model=model)
        else:
            extractor = AnthropicExtractor.from_environment(model=model)
    else:
        extractor = ScriptedExtractor(registry.product_names())
    engine = None
    if mode == "live" and search == "live" and not links_only:
        engine = extractor.answer_engine(synthesis_model or model)
    return AssistantService(registry, extractor, search_mode=SearchMode(search), answer_engine=engine,
                            portal_check=check, vocabulary=vocabulary, guidance=guidance,
                            search_adapter=adapter)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local support assistant demonstration")
    parser.add_argument("--mode", choices=("offline", "portal", "live"), required=True,
                        help="offline: scripted demo extractor.  portal: scripted chat and "
                             "My OpenText at startup or on demand with --search live.  live: Anthropic API "
                             "(sends message text to Anthropic).")
    parser.add_argument("--once", action="store_true",
                        help="Run one StarTeam question with --mode portal --search live, then exit.")
    parser.add_argument("--check-portal", action="store_true",
                        help="Run the interactive OpenText startup check before live chat.")
    parser.add_argument("--prompt-key", action="store_true",
                        help="Enter the Anthropic API key privately instead of using ANTHROPIC_API_KEY.")
    parser.add_argument("--model", default="claude-haiku-5-5",
                        help="Anthropic model id for live mode (default: %(default)s)")
    answers = parser.add_mutually_exclusive_group()
    answers.add_argument("--synthesis-model", help="Model for public manual answers (defaults to --model)")
    answers.add_argument("--links-only", action="store_true",
                         help="Disable public page retrieval and the second Anthropic call")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--search", default="not_configured",
                        choices=("not_configured", "live", "synthetic", "synthetic_denied",
                                 "synthetic_unavailable", "synthetic_no_matches"),
                        help="Knowledge base search mode.  synthetic: question-driven "
                             "search over the labelled offline fixture.  synthetic_*: every "
                             "search returns that outcome. Live: interactive My OpenText lookup.")
    args = parser.parse_args(argv)
    if (args.synthesis_model or args.links_only) and (args.mode, args.search) != ("live", "live"):
        parser.error("Answer model options require --mode live --search live")
    if args.once and (args.mode, args.search) != ("portal", "live"):
        parser.error("--once requires --mode portal --search live")
    if args.search == "live":
        if args.once and not sys.stdin.isatty():
            parser.error("Run live search from an interactive terminal.")
        try:
            import playwright.sync_api
        except ImportError:
            parser.error("Install requirements-portal.txt for interactive Chrome sign-in.")

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "httpx2", "httpcore", "httpcore2", "anthropic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    try:
        service = build_service(args.mode, args.model, args.search,
                                check_portal=args.check_portal, prompt_key=args.prompt_key,
                                once=args.once, synthesis_model=args.synthesis_model,
                                links_only=args.links_only)
    except Exception as error:  # ConfigurationError, fixture errors
        print(f"Cannot start: {error}", file=sys.stderr)
        return 2

    if args.once:
        question = "How do I compare two folders in StarTeam before merging them?"
        print(question)
        view = service.handle_turn(service.new_session(), question)
        retrieval = view["retrieval"]
        print("Approved query:", retrieval["query"])
        print("OpenText search outcome:", retrieval["outcome"])
        print(view["message"])
        for citation in view["citations"]:
            print(citation["title"], citation["url"])
        return 0 if view["citations"] else 1

    import uvicorn

    from src.web import create_app

    if args.mode == "live":
        print(f"LIVE MODE: messages are sent to Anthropic ({args.model}).  "
              "Use synthetic examples only.", file=sys.stderr)
        if args.search == "live" and not args.links_only:
            print(f"Public manual passages may be sent for a second, billable answer "
                  f"({args.synthesis_model or args.model}).", file=sys.stderr)
    print(f"Open http://127.0.0.1:{args.port}/  (mode: {args.mode}, search: {args.search})",
          file=sys.stderr)
    uvicorn.run(create_app(service, port=args.port), host="127.0.0.1", port=args.port,
                workers=1, server_header=False, log_level="info", timeout_graceful_shutdown=5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
