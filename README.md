# GoDrive AI — Central de atendimento e reservas

Assistente comercial com IA para telefone, WhatsApp e chat do site, integrado com o Rentals.

- **Estado e próximos passos:** `PROJECT_STATUS.md`
- **Arquitetura:** `docs/ARQUITETURA.md` · **Custos:** `docs/CUSTOS.md` · **Segurança/RGPD:** `docs/SEGURANCA_RGPD.md`
- **Pedido ao fornecedor do Rentals:** `docs/PEDIDO_API_RENTALS.md`

## Arrancar localmente
```bash
pip install -r requirements.txt
cp .env.example .env        # preencher SECRET_KEY e BOOTSTRAP_ADMIN_*
python -m pytest -q         # testes automáticos
python scripts/seed_demo.py # opcional: dados fictícios de demonstração
uvicorn app.main:app --reload
# painel: http://localhost:8000/admin
```

## Endereços
| Endereço | Para quê |
|---|---|
| `/admin` | Painel de gestão |
| `/api/chat` | Chat do website |
| `/webhooks/whatsapp` | Webhook da Meta (WhatsApp Cloud API) |
| `/voice/v1/chat/completions` | "Custom LLM" para a plataforma de voz |
| `/webhooks/voice/events` | Eventos de chamada (fim, duração, resumo) |
| `/health` | Verificação do estado |

## Organização do código
```
app/engine/     motor de conversa, ferramentas e regras de negócio, instruções, camada da IA
app/rentals/    interface do Rentals, simulação, adaptador real (por implementar)
app/channels/   WhatsApp, voz, chat do site
app/admin/      painel de gestão
app/maintenance.py  retenção de dados (RGPD)
tests/          testes automáticos
```
