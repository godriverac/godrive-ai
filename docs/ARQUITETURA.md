# Arquitetura do GoDrive AI

## Decisão em uma frase
Um único serviço próprio da GoDrive (o "cérebro") serve os três canais, com o Claude (Anthropic) como modelo de IA, a API oficial do WhatsApp da Meta ligada diretamente, uma plataforma de voz (Vapi) apenas para a parte de áudio, e PostgreSQL alojado na UE.

```
 Telefone ──► Vapi (voz: atender, ouvir, falar, interrupções) ──┐
                                                               │  "Custom LLM" (formato OpenAI)
 WhatsApp ──► Meta Cloud API (webhook assinado) ───────────────┼──► GoDrive AI (FastAPI, código da GoDrive)
                                                               │      ├─ Motor de conversa + regras de negócio
 Website ───► Widget de chat (/api/chat) ──────────────────────┘      ├─ Ferramentas (cotações, reservas, humano)
                                                                      ├─ Adaptador Rentals (simulado ⇄ real)
                                                                      ├─ Painel de gestão (/admin)
                                                                      └─ PostgreSQL (UE)
                                                                             │
                                                                  Rentals (API do fornecedor)
```

## Escolhas e porquê

| Tema | Escolha | Alternativas analisadas | Motivo |
|---|---|---|---|
| Cérebro / lógica | Serviço próprio em Python (FastAPI) | n8n, lógica dentro da plataforma de voz | Uma só inteligência para todos os canais; regras críticas (preço, confirmação, duplicados) testadas em código; sem dependência de fornecedor. n8n não é necessário. |
| Modelo de IA | Anthropic Claude (Sonnet para texto, Haiku para voz) | OpenAI | Bom uso de ferramentas e multilingue; a camada `llm.py` permite trocar de fornecedor sem reescrever. |
| Voz | **Vapi** como "Custom LLM" | Retell AI, ElevenLabs Agents, Twilio direto | Tarifa de plataforma fixa e baixa; deixa usar o nosso próprio motor (a mesma inteligência dos outros canais) e escolher reconhecimento/voz. Retell é alternativa válida e equivalente em preço. |
| Telefonia | Encaminhar o número atual da GoDrive por SIP para a Vapi | Número Twilio português | Um número móvel português na Twilio custa 135 USD/mês; o SIP de um operador português é normalmente mais barato e mantém o número conhecido dos clientes. |
| WhatsApp | API Cloud da Meta, ligação direta | Twilio, BSPs, Chatwoot | Sem margem de intermediários. Chatwoot dispensado: o painel já permite a um colaborador assumir e responder à conversa. |
| Base de dados | PostgreSQL gerido na UE (ex.: Supabase região Frankfurt, ou outro) | — | RGPD, backups automáticos. Em desenvolvimento usa SQLite. |
| Alojamento | Contentor Docker num fornecedor na UE | — | O código corre em qualquer fornecedor; não fica preso a nenhum. |

## Proteções implementadas (e testadas)
- **Preços**: a IA só vê preços devolvidos pelo Rentals; cada oferta fica guardada no servidor com um `quote_id` e prazo de validade. A IA não consegue definir nem alterar preços.
- **Confirmação expressa**: reservar exige `prepare_reservation` → resumo ao cliente → nova mensagem do cliente → `confirm_reservation`. Confirmar no mesmo turno é bloqueado pelo servidor (resiste a "prompt injection").
- **Revalidação**: imediatamente antes de criar, o preço e a disponibilidade voltam a ser consultados; se mudaram, a reserva é recusada e o cliente é informado.
- **Duplicados**: chave de idempotência por reserva, restrição única na base de dados, aviso de reserva sobreposta do mesmo cliente.
- **Dados de cartão**: números de cartão detetados (algoritmo de Luhn) são removidos antes de serem guardados ou enviados à IA.
- **Encaminhamento humano**: a IA para de responder; o colaborador responde pelo painel.
- **Painel**: palavras-passe com bcrypt, bloqueio após 5 tentativas, perfis (colaborador / gestor / administrador), proteção CSRF, registo de auditoria de todas as alterações.
- **WhatsApp**: assinatura `X-Hub-Signature-256` verificada; mensagens repetidas pela Meta não são processadas duas vezes.
- **Ambientes**: em produção, a aplicação recusa arrancar com configuração insegura (chave fraca, SQLite, Rentals simulado, sem HTTPS).

## Trocar o Rentals simulado pelo real
1. Implementar os métodos de `app/rentals/http_client.py` segundo a documentação do fornecedor.
2. `RENTALS_MODE=http`, `RENTALS_BASE_URL`, `RENTALS_API_KEY` no ficheiro `.env`.
3. Correr os testes. O resto da aplicação não muda.
