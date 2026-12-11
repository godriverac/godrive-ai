# Segurança e RGPD

## Implementado no código
| Requisito | Como | Teste |
|---|---|---|
| Autenticação segura | bcrypt, mínimo 12 caracteres, bloqueio 15 min após 5 falhas, sessão 8 h, cookie `SameSite=Strict` (+ `Secure` em produção) | `test_account_lockout` |
| Controlo de acessos | Perfis colaborador / gestor / administrador | `test_agent_role_cannot_change_settings` |
| Credenciais | Apenas em variáveis de ambiente (`.env`), nunca no código; `.env` excluído do Git | — |
| Registos de auditoria | Tabela `event_log`: logins, alterações de configuração (valor antigo e novo), reservas, encaminhamentos, erros | vários |
| Reservas duplicadas | Idempotência + restrição única + aviso de sobreposição | `test_full_booking_and_no_duplicates` |
| Manipulação de preços | Preços só do Rentals, cotação no servidor, revalidação antes de criar | `test_price_change_detected_before_booking`, `test_invented_quote_rejected` |
| Prompt injection | Regras fixas não editáveis; confirmação exige novo turno do cliente (validado pelo servidor); ferramentas limitadas | `test_ai_cannot_confirm_without_new_customer_message` |
| Limitação de permissões da IA | A IA só tem 10 ferramentas; não tem acesso a cancelar, reembolsar, alterar preços, nem ao painel | `test_unknown_tool_and_bad_args` |
| Validação de dados | Email, telefone, datas, estações, extras validados no servidor | vários |
| Cartões bancários | Removidos automaticamente antes de guardar ou enviar à IA; aviso ao cliente | `test_card_numbers_never_reach_ai_or_database` |
| Webhooks | Assinatura HMAC do WhatsApp; segredo partilhado na voz | `test_whatsapp_rejects_bad_signature`, `test_voice_requires_secret` |
| Retenção de dados | `python -m app.maintenance purge` apaga conversas com mais de `RETENTION_DAYS` (por omissão 365); anonimiza as que geraram reservas | `test_metrics_and_retention` |
| Separação de ambientes | `APP_ENV` development/test/production; produção recusa configuração insegura | `test_production_config_guard` |
| Cabeçalhos de segurança | nosniff, X-Frame-Options, HSTS em produção | — |

## A fazer na entrada em produção
- **Encriptação**: HTTPS obrigatório (certificado do alojamento); base de dados com encriptação em repouso (padrão nos fornecedores geridos); backups encriptados e diários com retenção de 30 dias.
- **Aviso de gravação de chamadas**: a mensagem inicial da chamada (configurada na Vapi) deve dizer que é um assistente virtual e que a chamada pode ser gravada. Os textos sugeridos (PT/EN) estão em `app/settings_store.py` (`recording_notice`) e serão colocados como primeira mensagem do assistente na Vapi. Se não for necessário gravar, desligar a gravação na Vapi.
- **Política de privacidade**: atualizar o site com: uso de assistente virtual, finalidades, prazos de retenção, subcontratantes (Anthropic, Meta, Vapi, alojamento), transferências internacionais e direitos dos titulares.
- **Contratos de subcontratação (DPA)** com cada fornecedor. Confirmar a residência dos dados e as cláusulas para transferências fora da UE.
- **Registo de atividades de tratamento** (art. 30.º RGPD) — acrescentar "atendimento automatizado".
- **Recuperação de propostas**: só a clientes com consentimento expresso (`marketing_consent`) e com modelos aprovados pela Meta.
- **Pedidos de titulares** (acesso/apagamento): por agora feitos manualmente pelo administrador; automatização prevista.
- **Rate limiting multi-servidor**: o atual é em memória (adequado a 1 servidor). Com várias instâncias, passar para Redis.
- **Autenticação de dois fatores** no painel: recomendada; prevista para a Fase 8.
