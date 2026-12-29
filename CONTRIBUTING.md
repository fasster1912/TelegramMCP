# Contributing

Small, complete improvements are welcome: installation, client compatibility, tests, error messages, documentation and security. Discuss large changes in an issue before investing time.

```sh
uv sync --locked
uv run python -m unittest discover -s tests -v
uv build --wheel
```

Use synthetic sessions and mocked Telegram responses in tests. No real account, login codes, message content or API credentials are required by the offline suite. Keep existing read-only defaults and opt-in writes intact, and document behavior changes. For an issue, include the version, OS and client, plus a reproducible synthetic example.

The repository is released under the [Unlicense](LICENSE); third-party dependencies keep their respective licenses.
