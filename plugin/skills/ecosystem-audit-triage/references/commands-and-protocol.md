# Protocolo de Coleta Read-Only via `ecosystem_ops.py`

Comandos determinísticos executados na fase de triagem sem mutação de estado nem alterações em configurações globais do Git ou do CLI `gh`.

## 1. Coleta de Issues e Labels GitHub (`gh-issues`)

```bash
python ../../../scripts/ecosystem_ops.py gh-issues --repos owner/repo-a,owner/repo-b --gh-user <conta-opcional> --state open --limit 100 --json
```

- Quando `--gh-user` for informado, o utilitário resolve o token em memória (`gh auth token --user <user>`) e injeta apenas em `GH_TOKEN` do subprocesso, **sem** executar `gh auth switch` nem alterar `~/.config/gh/hosts.yml`.

## 2. Paridade Git Local/Remota (`git-parity`)

```bash
python ../../../scripts/ecosystem_ops.py git-parity --repos ../repo-a,../repo-b --gh-user <conta-opcional> --remote-check --json
```

- Verifica `branch`, `ahead`, `behind`, `dirty`, `worktrees` e `parity_ok` somente em leitura (`-c core.fsmonitor=false`), sem alterar refs locais nem `git config`.
