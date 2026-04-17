# First Commit Checklist

Use this before your first GitHub push.

## Secrets and local files

- [ ] Confirm `.env` is not being committed
- [ ] Confirm `messages.db` is not being committed
- [ ] Confirm `session.session` is not being committed
- [ ] Rotate any bot token or API credential that may have been exposed previously
- [ ] Keep only placeholder values in `.env.example`

## Project sanity

- [ ] Run `python -m py_compile ingest.py process.py`
- [ ] Install dependencies with `pip install -r requirements.txt`
- [ ] Start Ollama locally and verify your chosen model exists
- [ ] Run `python ingest.py` and confirm Telegram login works
- [ ] Run `python process.py` and confirm it can read the database

## Repo setup

- [ ] Run `git init`
- [ ] Run `git status` and verify only intended files are staged
- [ ] Add a good repo name and short description on GitHub
- [ ] Review `README.md` for accuracy
- [ ] Make the first commit with a clear message such as `Initial commit`

## Suggested first push flow

```bash
git init
git add README.md FIRST_COMMIT_CHECKLIST.md .gitignore .env.example requirements.txt ingest.py process.py
git commit -m "Initial commit"
git branch -M main
git remote add origin <your-repo-url>
git push -u origin main
```
