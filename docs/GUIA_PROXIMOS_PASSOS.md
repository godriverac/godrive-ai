# Guia dos próximos passos — GoDrive AI

*Atualizado a 11/12/2026. Faça um passo de cada vez; no fim de cada um, envie ao Claude o que é pedido em "Enviar ao Claude".*
*Regra de ouro: **nunca** cole palavras-passe nem chaves secretas no chat. Elas vão para o cofre do GitHub (passo 4).*

---

## Passo 1 — Servidor no Hetzner (≈ 15 min · ≈ 6–10 €/mês + IVA)

**Para quê:** é o computador onde o assistente funciona 24 h por dia, com um endereço fixo (IP) que o Way2Rentals vai autorizar.

**1.1 Criar a conta**
1. Abrir **hetzner.com/cloud** → **Sign up**.
2. Email, palavra-passe e dados da empresa (GoDrive, NIF, morada).
3. Abrir o email de confirmação do Hetzner e clicar no link.
4. Adicionar cartão de crédito ou PayPal. O Hetzner pode pedir uma **verificação de identidade** (foto do documento). Pode demorar de minutos a algumas horas.

**1.2 Criar o projeto**
1. Entrar em **console.hetzner.cloud**.
2. **+ New project** → nome **GoDrive** → confirmar → clicar no projeto para entrar.

**1.3 Criar o servidor** — botão **Add Server** (ou "Create resource" → "Servers")

| Secção | Escolher |
|---|---|
| Location | **Falkenstein** ou **Nuremberg** (Alemanha) |
| Image | **Ubuntu 24.04** |
| Type | **Shared vCPU** → **x86 (Intel/AMD)** → **CX23** (ou o mais barato com 4 GB de RAM) |
| Networking | Deixar **Public IPv4** e **Public IPv6** ligados |
| SSH keys | **Add SSH key** → colar a chave abaixo → **Add SSH key** → confirmar que fica selecionada (visto) |
| Volumes, Firewalls, Placement groups, Labels, Cloud config | Não mexer |
| Backups | **Ligar** (≈ +20%; cópia diária do servidor) |
| Name | `godrive-ai` |

Chave a colar (é a parte pública, pode ser partilhada):
```
ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIDSf1S6zOFCmXXhELSm9rr20O6KH8nGVZjfyCDoxmdw7 godrive-ai-deploy
```

**1.4 Confirmar e comprar**
1. Ver o **preço mensal** à direita/no fundo (≈ 6–10 € + IVA). Se for muito diferente, parar e enviar captura ao Claude.
2. **Create & Buy now**.
3. Em ≈ 1 minuto o servidor fica com bolinha **verde** / "Running".

**Como confirmar:** na lista aparece "IPv4" com um número tipo **49.12.34.56**. O Hetzner **não** envia palavra-passe por email (é normal: usamos a chave).

**Enviar ao Claude:** o número **IPv4**.

---

## Passo 2 — Way2Rentals autoriza o IP (faz o Claude)

O Claude responde ao Fábio Cabrita (mesma conversa de email, a partir da conta do João) com o IP, pedindo que o juntem à lista de IPs autorizados e enviem o código da réplica de testes.

**O João não precisa de fazer nada.** Recebe a resposta deles no email; o Claude lê-a e ajusta.

---

## Passo 3 — Chave da inteligência artificial (Anthropic) (≈ 10 min · 20–50 USD de crédito inicial)

1. Abrir **console.anthropic.com** → **Sign up** (com email da GoDrive).
2. Criar a organização com o nome **GoDrive Rent-a-Car**.
3. Menu **Settings → Billing** → **Buy credits** (ou "Add credits") → 20 a 50 USD. Pode ativar **auto-reload** mais tarde.
4. Menu **API Keys** → **Create Key** → nome `godrive-ai-producao` → **Create**.
5. Aparece uma chave que começa por `sk-ant-...`. **Copie-a para um local seguro** (ex.: gestor de palavras-passe ou nota temporária no telemóvel). Só é mostrada uma vez.
6. **Não a envie ao Claude.** Vai ser colada no passo 4.

**Enviar ao Claude:** só a mensagem "chave Anthropic criada".

---

## Passo 4 — Guardar as chaves no cofre do GitHub (≈ 10 min)

**Para quê:** o GitHub guarda as palavras-passe num cofre ("Secrets"). Ninguém as consegue voltar a ler — só o sistema de instalação as usa.

Depois do passo 1, o Claude envia-lhe **três ficheiros de texto**, um por Secret:

| Nome do Secret | Conteúdo | O que o João faz |
|---|---|---|
| `SERVER_IP` | O IP do servidor | Copiar e colar |
| `SSH_PRIVATE_KEY` | A parte secreta da chave do servidor | Copiar e colar (todo o texto, incluindo as linhas BEGIN/END) |
| `APP_ENV_FILE` | Todas as configurações | Completar **3 espaços** marcados `COLAR_AQUI`: chave Anthropic (passo 3), e a **password** e o **secret** do Way2Rentals (estão no email do Fábio de 10/12) — depois copiar e colar tudo |

**Como colar cada um:**
1. Abrir **github.com/godriverac/godrive-ai**.
2. Separador **Settings** (no topo do repositório; no telemóvel pode ser preciso escolher "Versão para computador" no navegador).
3. Menu à esquerda: **Secrets and variables** → **Actions**.
4. **New repository secret**.
5. **Name:** o nome exato (ex.: `SERVER_IP`) · **Secret:** colar o conteúdo · **Add secret**.
6. Repetir para os outros dois.
7. **Apagar** do telemóvel/computador os ficheiros e a nota com a chave Anthropic.

**Como confirmar:** a página "Actions secrets" mostra os 3 nomes (os valores nunca aparecem — é normal).

**Enviar ao Claude:** "Secrets colocados".

---

## Passo 5 — Endereço ai.godrive.pt (≈ 5 min, por quem gere o domínio godrive.pt)

**Para quê:** o WhatsApp só envia mensagens para endereços seguros (https).

Quem gere o domínio (empresa do site ou fornecedor onde o godrive.pt foi comprado) cria um registo DNS:
- **Tipo:** A
- **Nome / Host:** `ai`
- **Valor / Aponta para:** o IP do servidor (passo 1)
- **TTL:** o que vier por omissão

**Se não souber quem gere:** diga ao Claude onde foi comprado o godrive.pt (ex.: PTisp, Amen, GoDaddy) e ele indica os passos exatos.

**Enviar ao Claude:** "DNS criado".

---

## Passo 6 — Instalação automática (≈ 10 min, quase tudo sozinho)

1. Abrir **github.com/godriverac/godrive-ai** → separador **Actions**.
2. À esquerda: **testes-e-instalacao** → botão **Run workflow** → **Run workflow** (verde).
3. Esperar ≈ 5–10 min. Aparece um **visto verde** quando termina.
4. Abrir **https://ai.godrive.pt/admin** → deve aparecer a página de entrada do **GoDrive AI**.

**Se aparecer uma cruz vermelha:** enviar captura ao Claude.
**Enviar ao Claude:** captura da página de entrada.

---

## Passo 7 — Verificação da empresa na Meta (começar já; a Meta demora dias)

**Para quê:** sem empresa verificada não é possível ligar o WhatsApp ao assistente.

1. Abrir **business.facebook.com** com a conta que administra a página da GoDrive.
2. **Definições** (roda dentada) → **Centro de segurança** → **Verificação da empresa** → **Iniciar verificação**.
3. Preencher nome legal, morada, telefone e site (godrive.pt) exatamente como na **certidão permanente**.
4. Carregar um documento oficial: **certidão permanente** ou documento com NIF.
5. Escolher a forma de confirmação (email @godrive.pt é o mais rápido, ou telefone).

**Enviar ao Claude:**
- Estado da verificação (pendente/aprovada);
- Qual o **número de WhatsApp** que a GoDrive usa hoje e se está na app **WhatsApp Business**.

---

## Passo 8 — Email de confirmação (≈ 10 min)

**Enviar ao Claude:**
1. De que endereço saem as confirmações (ex.: reservas@godrive.pt);
2. Qual o fornecedor de email da GoDrive (Google Workspace, Microsoft 365 ou outro).

O Claude envia depois os passos exatos para criar uma **palavra-passe de aplicação** (própria para sistemas), que também vai para o cofre do GitHub — não para o chat.

---

## Passo 9 — Conteúdos para o assistente (≈ 1–2 h, pode ser feito a qualquer momento)

Enviar ao Claude (texto, Word, PDF ou fotografias servem):
- **Condições de aluguer:** idade mínima, anos de carta, caução (valores por categoria), combustível, quilometragem, cancelamento, documentos necessários, condutor adicional, saída para Espanha;
- **Estações:** morada, horários, como funciona o shuttle / ponto de encontro no aeroporto, telefone;
- **Perguntas frequentes** que os clientes fazem mais;
- **Texto do email de confirmação** que usam hoje no Rentals;
- **Quem responde** quando o assistente passa a conversa a uma pessoa, e em que horário.

---

## Resumo — o que fazer agora

| Ordem | Passo | Quem | Tempo |
|---|---|---|---|
| 1 | Servidor Hetzner | João | 15 min |
| 2 | Pedir autorização do IP ao Way2Rentals | Claude | — |
| 3 | Chave Anthropic | João | 10 min |
| 4 | Colar os 3 Secrets no GitHub | João (com ficheiros do Claude) | 10 min |
| 5 | Registo DNS ai.godrive.pt | Quem gere o domínio | 5 min |
| 6 | Instalação | João carrega num botão | 10 min |
| 7 | Verificação Meta | João | 15 min + espera |
| 8 | Email de confirmação | João + Claude | 10 min |
| 9 | Conteúdos | João / equipa | 1–2 h |

Os passos **1, 3, 7 e 9** podem ser feitos já e em paralelo.
