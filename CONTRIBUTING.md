# Contributing to SkillMatch

Thanks for taking the time to help. Bug reports, ideas and pull requests are all welcome.

## Getting set up

Follow the setup steps in the [README](README.md) to run the project locally. Copy `.env.example` to `.env` where the README asks you to, and never commit real secrets.

## Before you open a pull request

Run the same checks that CI runs, and make sure they pass. For the API tests, follow the one-time test database setup in the [README Tests section](README.md#tests) first:

```bash
# API
cd apps/api
pip install -e ".[dev]"
ruff check .
mypy app
pytest

# Web
cd ../web
npm ci
npm run lint
npm run typecheck
npm run build
```

## Making a change

1. Open an issue first for anything bigger than a small fix, so we can agree on the approach.
2. Create a branch from `main` with a short, descriptive name, such as `fix/login-redirect`.
3. Keep each pull request focused on one change, and add or update tests for the behaviour you touch.
4. Write a clear description: what changed, why, and how you tested it. Screenshots help for UI changes.

## Reporting bugs

Use the **Bug report** issue template. Include steps to reproduce, what you expected and what happened instead.

## Security

Please don't open a public issue for a security problem. Contact the maintainer, [@rajak73](https://github.com/rajak73), privately first.

## Licence

By contributing, you agree that your contributions are licensed under the [MIT Licence](LICENSE).
