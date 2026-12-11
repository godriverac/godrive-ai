# Arranque do assistente WhatsApp (antes da API do Way2Rentals)

**Decisão (08/12/2026):** começar pelo WhatsApp, a tempo da campanha de janeiro de 2027. A ligação ao Way2Rentals entra depois, quando houver documentação.

## Como funciona nesta fase ("modo pedidos de orçamento")
1. O cliente escreve para o WhatsApp da GoDrive, diretamente ou a partir de um anúncio, do site ou do Instagram.
2. O assistente responde de imediato, 24 h por dia, no idioma do cliente. Esclarece dúvidas com as perguntas frequentes e as condições definidas no painel. Depois recolhe o pedido: locais, datas e horas, pessoas, bagagem, caixa automática, cadeiras de criança, voo e nome.
3. O pedido aparece no painel, em **Pedidos de orçamento**. Um colega envia o preço e marca o resultado (proposta enviada / reservou / não avançou), o que alimenta a taxa de conversão.
4. **O assistente nunca dá preços, disponibilidade nem confirma reservas nesta fase.** Isto está garantido pelo sistema: as ferramentas de preço nem sequer existem neste modo.
5. Se um colega responder pela app no telemóvel, o assistente deixa de responder nessa conversa. Também pode assumir a conversa pelo painel.
6. As conversas que vêm de anúncios ficam identificadas com a origem, para medir o resultado da campanha.

Quando o Way2Rentals estiver ligado, basta mudar uma configuração (`RENTALS_MODE`) e o mesmo assistente passa a dar preços reais e a reservar.

## O que é preciso da GoDrive
| # | O quê | Custo | Tempo |
|---|---|---|---|
| 1 | **Conta Anthropic** (console.anthropic.com) em nome da GoDrive → Settings → API Keys → Create Key. Enviar-me a chave por um meio seguro. | Pré-pagamento de 20–50 USD para começar | 10 min |
| 2 | **Autorizar o servidor na UE** (alojamento + base de dados com cópias de segurança). Eu preparo tudo; a conta fica em nome da GoDrive. | ≈ 45–75 €/mês (a confirmar antes de contratar) | 30 min com a minha orientação |
| 3 | **Meta**: acesso de administrador ao Meta Business Suite da GoDrive e verificação da empresa (pode pedir certidão permanente ou outro documento). | Gratuito | Dias (depende da Meta) |
| 4 | **Número de WhatsApp**: dizer qual número usam hoje e se está na app WhatsApp Business. Se estiver, pode ficar na app e ser ligado ao assistente ao mesmo tempo ("coexistência"). | — | — |
| 5 | **Conteúdos**: condições de aluguer (idade, caução, combustível, cancelamento), moradas e horários das estações e pontos de entrega, horário da equipa, prazo de resposta aos orçamentos e as perguntas mais frequentes dos clientes. | — | 1–2 h |
| 6 | **Quem responde aos orçamentos** e com que prazo-objetivo (ex.: 30 min em horário de expediente). | — | — |

## Custos de funcionamento
- **IA:** ≈ 0,03–0,06 USD por conversa.
- **WhatsApp (Meta), respostas a quem escreve:** as primeiras 1.000 respostas de serviço por mês são gratuitas. Desde 28/09/2026, as conversas iniciadas por anúncios Click-to-WhatsApp têm uma janela gratuita de até 7 dias.
- **Mensagens fora da janela de 24 h:** exigem um modelo aprovado pela Meta. Cada mensagem de utilidade custa ≈ 0,0142 € e cada mensagem de marketing ≈ 0,049 €.
- **Servidor:** ver o ponto 2 acima.

## Ligação ao plano de marketing
- Anúncios **Click-to-WhatsApp** no Facebook e no Instagram: o cliente toca no anúncio e fala logo com o assistente. A conversa fica gratuita durante a janela da Meta e a origem fica registada no painel.
- Botão e código QR do WhatsApp no site, no Instagram, no Perfil de Empresa no Google e nos emails à base de clientes.
- Para a diáspora e as agências: atendimento em vários idiomas e a qualquer hora, com fusos horários diferentes.

## Calendário proposto
| Semana | O quê |
|---|---|
| 1 (até 14/12) | Chave da IA, servidor e conteúdos → testes reais em 6 idiomas no chat de teste do painel |
| 2 (até 21/12) | Meta verificada + número ligado → testes com números da equipa |
| 3 (até 31/12) | Arranque controlado: só clientes reais, sem anúncios. Acompanhamento diário das conversas e afinação |
| Janeiro 2027 | Arranque da campanha com anúncios Click-to-WhatsApp |

## Pontos a validar com as contas reais
- Formato exato das mensagens enviadas pela app quando o número está em coexistência. O sistema está preparado, mas falta confirmar.
- Se a coexistência fica disponível com ligação direta à Meta ou se exige um parceiro oficial. Alternativa: um número novo, dedicado ao assistente.
- As mensagens de voz ainda não são transcritas: o assistente pede ao cliente que escreva. Fica como próximo passo.
