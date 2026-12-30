---
name: terraform-iac
license: MIT
compatibility: "Requer Terraform >= 1.11 (ou OpenTofu compatível) e autenticação federada OIDC/WIF ou ADC."
description: "Infraestrutura como Código segura com Terraform: state remoto com lock, .terraform.lock.hcl versionado, zero segredos no tfstate (OIDC/WIF, IAM Auth, ephemeral e *_wo em Terraform >= 1.11), desacoplamento sem terraform_remote_state, refatoração segura e segregação Plan vs Apply. Use ao projetar, revisar ou refatorar Terraform. Não use para padrões Azure AVM/WAF (use azure-terraform-waf) ou OIDC Entra/Fabric (use entra-fabric-oidc)."
---

# Terraform / IaC Seguro e Auditável (`terraform-iac`)

Padrão agnóstico de nuvem para escrita, revisão e refatoração de código Terraform garantindo integridade do estado, zero segredos no `.tfstate`, desacoplamento cross-repo e segregação Plan vs Apply.

Consulte blocos declarativos e checklist de CI/paridade em [State, Segurança e Refatoração](references/state-seguranca-e-refatoracao.md).

## Quando NÃO usar

- Para arquitetura e módulos Azure Verified Modules (AVM), WAF/CAF, Key Vault e Private Endpoints -> use [azure-terraform-waf](../azure-terraform-waf/SKILL.md).
- Para provisionamento específico de OIDC federado entre GitHub Actions, Microsoft Entra ID e Microsoft Fabric -> use [entra-fabric-oidc](../entra-fabric-oidc/SKILL.md).
- Para workflows genéricos do GitHub Actions sem recursos Terraform -> use [pipeline-ci-cd](../pipeline-ci-cd/SKILL.md).

## Regras Invioláveis

1. **Estado Remoto e Lockfile:** use backend remoto versionado com lock (nunca versione `*.tfstate`), versione `.terraform.lock.hcl` e fixe `required_version` e providers em `versions.tf`.
2. **Zero Segredos no `.tfstate`:** proibido gerar senhas/chaves/certificados persistidos no state; use **OIDC / WIF** ou **IAM Auth**. Quando inevitável na criação, use `ephemeral` + atributos `*_wo` (`Terraform >= 1.11`).
3. **Desacoplamento Cross-Repo:** proibido `data "terraform_remote_state"`. Consuma IDs via *data sources* nativos com `lifecycle { postcondition }` ou serviço de parâmetros (ex.: **Parameter Manager**).
4. **Refatoração e Proteção Stateful:** use blocos declarativos `moved`, `import` e `removed` com `lifecycle { destroy = false }` (nunca `terraform state mv` manual) e proteja ativos stateful com `lifecycle { prevent_destroy = true }`.
5. **Segregação Plan vs Apply e Operação do Agente:**
   - Identidade de PR executa apenas `terraform plan` (leitura); `terraform apply` roda só em branch protegida após aprovação humana.
   - O agente só executa `terraform fmt`, `terraform validate` e `terraform plan` somente leitura — nunca `apply`, `destroy`, `import`, `state`, `taint`, `untaint` ou `force-unlock`.
   - Nunca persista `terraform show -json`, `terraform output -json`/`-raw` ou `tfplan.json` em logs ou artifacts.
6. **Paridade, Drift e Gate Opt-in:** mantenha paridade `modules/` ↔ `environments/`, configure `ignore_changes` para imagens geridas por CD externo e `user_project_override`/`billing_project` quando exigido, detecte desvios com `terraform plan -detailed-exitcode` e habilite `tf-format` (`terraform fmt -check -recursive`) via [references/state-seguranca-e-refatoracao.md](references/state-seguranca-e-refatoracao.md).
