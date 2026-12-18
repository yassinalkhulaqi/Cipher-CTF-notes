## Summary

<!-- What does this change do, and why? -->

## Type of change

- [ ] Feature (`feat`)
- [ ] Fix (`fix`)
- [ ] Documentation (`docs`)
- [ ] Tests (`test`)
- [ ] Refactor or chore

## Checklist

- [ ] `python3 -m ruff check .` and `python3 -m ruff format --check .` pass
- [ ] `PYTHONPATH=src python3 -m mypy src` passes
- [ ] `PYTHONPATH=src python3 -m pytest -q -p no:asyncio` passes
- [ ] Frontend gates pass when `frontend/` changed (`npm test`, `npm run format:check`, `npm run build`)
- [ ] Tests cover the new behavior (no weakened or deleted assertions)
- [ ] Documentation updated (`docs/`, README, or the feature guide)
- [ ] No new runtime dependencies, no network calls, no telemetry
- [ ] No secrets, credentials, or personal data in the diff

## Related issues

<!-- e.g. Closes #123 -->
