# SupportPilot-AI Project Instructions & Git Workflow Rules

## Permanent Git Workflow Rules

1. Har chhoti, logically complete task/change ke foran baad Git commit karna hai.
2. Multiple unrelated changes ko ek hi bara commit bana kar accumulate nahi karna.
3. Har commit se pehle `git status` aur relevant `git diff` inspect karna hai.
4. Sirf us completed task ki relevant files stage karni hain. Blind `git add .` avoid karna hai.
5. `.env`, API keys, credentials, database files, logs, `node_modules`, build output aur private data kabhi commit nahi karna.
6. Har commit ka clear, descriptive Conventional Commit message use karna hai, jaise:
   - `fix: prevent missing tracking details from being invented`
   - `test: add delivery edge-case coverage`
   - `docs: document workflow integration requirements`
7. Commit successful hone ke baad commit hash aur message report karna hai.
8. Agar tests fail hon to bina report kiye commit mat karna.
9. Agar koi task incomplete ho to usay completed show mat karna.
10. **Har future Gemini CLI session mein kaam shuru karne se pehle `GEMINI.md` read karna lazmi hai.**
11. Har naye session mein existing Git history aur current working tree check karna hai, taake pehle se completed kaam dobara na ho.
12. Local commits lazmi hain. GitHub par `push` sirf explicit permission ke baad karna hai.

*Yaad rakho: SupportPilot-AI mein har chhoti completed change ke baad commit karna permanent project rule hai. Is rule ko future sessions mein bhi follow karna hai.*
