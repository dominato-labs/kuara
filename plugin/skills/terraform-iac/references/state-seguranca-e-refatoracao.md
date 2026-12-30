# State Remoto, Refatoração Segura e Checklist Terraform

Referência operacional detalhada para módulos e pipelines Terraform com foco em integridade de estado, zero segredos e validação shift-left.

## 1. Estado Remoto, Lock e Reprodutibilidade

- **State remoto obrigatório com locking:** armazene o estado em backend remoto versionado e criptografado (ex.: GCS com versionamento ou Azure Storage com blob versioning e lease/lock). Nunca versione `*.tfstate` ou `*.tfstate.*` no Git.
- **Lockfile de providers versionado:** mantenha `.terraform.lock.hcl` commitado no repositório para garantir hashes determinísticos entre execuções locais e pipelines de CI/CD.
- **Pinning explícito:** fixe `required_version` e restrições de versão de providers (`~>`) em `versions.tf` antes de adicionar recursos.

## 2. Zero Segredos no Código e no `.tfstate`

- **Proibido gerar ou persistir segredos no state:** nunca declare recursos ou blocos que gravam senhas, chaves privadas ou tokens no `.tfstate` (ex.: `azuread_application_password`, `azuread_service_principal_password`, `azuread_application_certificate`, `azuread_service_principal_certificate`, chaves de acesso estáticas ou `random_password` persistido em recurso padrão).
- **Identidade federada e curta duração:** autentique pipelines e workloads via **OIDC / Workload Identity Federation (WIF)** ou **IAM Auth** em vez de credenciais estáticas.
- **Atributos efêmeros e write-only (Terraform `>= 1.11`):** quando um recurso exigir valor sensível na criação (como senha inicial de banco administrado sem suporte exclusivo a IAM Auth), utilize blocos `ephemeral` combinados com atributos write-only (`*_wo`, como `password_wo`) para impedir que o segredo seja gravado no `.tfstate` ou no plano salvo.

## 3. Refatoração Segura e Proteção Stateful

- **Renomeação e movimentação:** use blocos declarativos `moved { from = ... to = ... }` em vez de `terraform state mv` manual.
- **Adoção de recursos existentes:** use blocos `import { to = ... id = ... }` para trazer infraestrutura existente ao controle declarativo sem recriação.
- **Desacoplamento sem destruição:** ao remover um recurso apenas do controle do Terraform mantendo-o ativo na nuvem, use blocos `removed` com `lifecycle { destroy = false }`.
- **Recursos stateful protegidos:** bancos de dados, buckets de estado, cofres e identidades críticas devem declarar `lifecycle { prevent_destroy = true }` para bloquear destruição acidental.

## 4. Checklist Operacional, Paridade e Gate Opt-in `tf-format`

- **Imagens imutáveis com CD externo:** quando um pipeline externo atualizar a tag/digest de imagem em runtime, declare `lifecycle { ignore_changes = [...] }` no atributo correspondente para impedir *rollback* acidental no `apply`.
- **Paridade `modules/` ↔ `environments/` e projeto de cota:** mantenha assinaturas, versões e restrições consistentes entre `modules/*` e `environments/*`; quando o provedor exigir projeto de faturamento/cota explícito, configure `user_project_override` e `billing_project`.
- **Proibido publicar `tfplan.json` e *drift detection*:** nunca publique `tfplan.json` como artifact de CI ou log persistido. Agende *drift detection* periódica somente leitura com `terraform plan -detailed-exitcode` (código `2` sinaliza desvio real).
- **Gate opt-in `tf-format`:** para manter o pack padrão 100% `stdlib-only`, habilite a checagem de formatação (`terraform fmt -check -recursive`) no `harness.toml` do projeto quando a CLI estiver disponível:
  ```toml
  [[gates]]
  name = "tf-format"
  command = ["terraform", "fmt", "-check", "-recursive"]
  group = "stack"
  fast = true
  requires_glob = "**/*.tf"
  ```
