# Custos estimados do GoDrive AI

> Preços consultados a 07/12/2026. São **estimativas** e devem ser confirmadas antes de qualquer contratação. Valores variáveis em USD (moeda em que estes fornecedores faturam).

## Preços de referência
| Componente | Preço | Fonte |
|---|---|---|
| Vapi (plataforma de voz) | 0,05 USD/min; reconhecimento, voz e modelo à parte, ao preço do fornecedor | docs.vapi.ai/pricing |
| Retell AI (alternativa) | infraestrutura 0,055 USD/min; total típico 0,07–0,31 USD/min | retellai.com/pricing |
| Twilio Portugal | receber chamadas num número móvel: 0,0107 USD/min + 135 USD/mês pelo número; SIP próprio (BYOC): 0,004 USD/min | twilio.com/voice/pricing/pt |
| WhatsApp (Meta, Portugal) | marketing 0,049 €/msg; utilidade 0,0142 €/msg; respostas de serviço dentro da janela de 24 h: 1.000/mês gratuitas (acima disso, confirmar a tarifa na tabela da Meta) | tabela da Meta, em vigor desde 01/10/2026 |
| Claude Sonnet 5 / Haiku 4.5 | 2/10 USD e 1/5 USD por milhão de tokens (entrada/saída) | platform.claude.com/pricing |

## Custo por minuto de chamada (estimativa)
| Parcela | USD/min |
|---|---|
| Vapi plataforma | 0,050 |
| Reconhecimento de fala (multilingue) | ~0,010 (a confirmar) |
| Voz sintetizada natural | ~0,040 (a confirmar; varia muito com o fornecedor) |
| IA (Claude Haiku, com cache de instruções) | ~0,030 |
| Receber a chamada (SIP / Twilio) | 0,004–0,011 |
| **Total** | **≈ 0,13–0,14 (intervalo realista 0,12–0,20)** |

## Simulação mensal — chamadas (duração média assumida: 3 minutos)
| Chamadas/mês | Minutos | Custo variável (0,14 USD/min) | Intervalo (0,12–0,20) |
|---|---|---|---|
| 500 | 1.500 | ≈ 210 USD | 180–300 USD |
| 1.000 | 3.000 | ≈ 420 USD | 360–600 USD |
| 2.500 | 7.500 | ≈ 1.050 USD | 900–1.500 USD |
| 5.000 | 15.000 | ≈ 2.100 USD | 1.800–3.000 USD |

## WhatsApp e chat (por conversa)
- IA (Claude Sonnet, ~8 trocas): ≈ 0,03–0,06 USD por conversa.
- Meta: respostas dentro da janela de 24 h → as primeiras 1.000 respostas por mês são gratuitas. Uma confirmação enviada fora da janela custa ≈ 0,0142 €. Mensagens de recuperação de propostas (marketing) custam ≈ 0,049 € cada e exigem consentimento.
- Exemplo: 1.000 conversas/mês ≈ 30–60 USD de IA, mais as tarifas da Meta acima das 1.000 respostas gratuitas.

## Custos fixos mensais (estimativa)
| Item | Custo |
|---|---|
| Alojamento do servidor (UE) | 15–40 € |
| Base de dados PostgreSQL gerida, com backups (UE) | ~25 USD |
| Número de telefone | 0 € se usar o número atual por SIP; ou 135 USD (número móvel Twilio PT) |
| Domínio / certificados | incluído ou ~1 €/mês |
| **Total fixo** | **≈ 45–75 €/mês** (sem número Twilio) |

## Desenvolvimento e manutenção
- Desenvolvimento: feito nesta plataforma, sem custo de fornecedor externo.
- Manutenção: atualizações de dependências, monitorização e ajustes de instruções. Estimativa de 2–6 h/mês. Se recorrer a um técnico externo pontual, conte com esse tempo.
- Custo da API do Rentals: desconhecido; incluído no pedido ao fornecedor.

**Comparação útil:** 1.000 chamadas de 3 minutos ≈ 420 USD/mês. É uma fração do custo de um posto de trabalho dedicado a tempo inteiro, e o serviço está disponível 24 h por dia.
