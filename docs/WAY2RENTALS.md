# Integração Way2Rentals — ponto de situação

**Fonte:** resposta do suporte Way2Rentals (Fábio Cabrita, 10/12/2026) + documentação "Way2Rentals API V2.0" (31 páginas, anexo do email).
**Credenciais:** recebidas por email. **Não estão em nenhum documento nem no código.** Vão apenas para o ficheiro `.env` do servidor.

## O que a API permite (e como o GoDrive AI o usa)
| Necessidade | Way2Rentals | No GoDrive AI |
|---|---|---|
| Autenticação | Login → "challenge" → token SHA-256 (24 h, preso ao IP) | ✅ Implementado e validado com o exemplo da documentação |
| Estações | `getLocals`: nome, horários, fora de horas. **Sem moradas nem coordenadas** | ✅ Nomes e horários vêm do Way2Rentals; moradas, shuttle e localização vêm do painel |
| Grupos de viaturas | `getGroups`: descrição e foto. Lugares, caixa e combustível vêm na disponibilidade. **Sem bagagem** | ✅ |
| Disponibilidade e preço | `getAvailabilityByGroup`: preço com IVA (normal e pagamento no levantamento) + taxas automáticas; variantes de preço (ex.: "Zero Excess") | ✅ Cada variante aparece como opção própria — ótima para vender a franquia zero |
| Extras e seguros | `getExtras`, `getInsurances` (por dia/contrato, mínimos e máximos) | ✅ Regras de cálculo implementadas e testadas |
| Caução e texto das condições | **Não existem na API** | Preencher no painel (perguntas frequentes/notas) |
| Criar reserva | 2 passos: criar (não bloqueia, expira em 72 h) → confirmar | ✅ Cria → **verifica que o total não excede o que o cliente aceitou** (senão anula) → confirma |
| Duplicados | Sem chave de idempotência; recomendam confirmar só o id criado | ✅ O id criado é guardado e reutilizado em novas tentativas; testado |
| Consultar / cancelar | `getBooking`, `cancelBooking` | ✅ Consulta; o cancelamento é usado internamente |
| Alterar reserva | `updateBookingMinified` (até passar a contrato) | ⏳ Continua a ir para um colaborador (pode ser ativado depois) |
| Prolongar aluguer | Não existe | Vai para um colaborador |
| Link de pagamento | Não existe | Link Reduniq (ver `docs/PAGAMENTOS.md`); reservas ao preço pré-pago |
| Notificações automáticas | Não existem | — |
| Emails/SMS ao cliente | A API não envia nada | O GoDrive AI tem de enviar a confirmação (WhatsApp já envia; email por fazer) |

## Respostas do suporte de 11/12/2026 (já aplicadas no código)
| Tema | Resposta | No GoDrive AI |
|---|---|---|
| rent_id de produção | **345** (o 352 foi um lapso) | `.env.example` corrigido |
| Chave API | 200 € + IVA, **pagamento único**; fatura enviada para contabilidade@gruponortecar.com | — |
| Tarifa | "Online" (a do website), já associada à chave | — |
| Agência | Não existe "Tarifa Online" como agência; "Online" é a tarifa. **Recomendam sem agência** (com agência, a fatura iria para a agência) | Sem agência (`W2R_AGENCY_ID` vazio) |
| Pagamento no levantamento | Enviar `poa=1`; `price_poa` = `price` (não há regras próprias) | ✅ |
| Origem | Campo `source` com o **id** da origem (`booking/getDocumentSources`): 2 = Telefone (Direto), 5 = WhatsApp, 6 = Online - Site | ✅ WhatsApp → 5, telefone → 2, chat do site → 6. Opcional: criar origens "GoDrive AI — …" no Rentals e trocar os ids |
| Formato do corpo | **Só formulário** (sem JSON) | ✅ Corrigido; os testes rejeitam JSON |
| Extras/seguros | Texto com lista JSON de ids, ex. `[3,5]`; unidades repetem o id | ✅ Corrigido |
| Email de confirmação | O do Rentals **não** sai para reservas por API; recomendam que seja a nossa central a enviar | ✅ O nosso email fica ligado |
| Pagamento registado mais tarde | `booking/addPayment` (documentId, paymentType, paymentMode, value, reference) | ✅ Programado; faltam os ids de tipo e modo de pagamento (consultar no 1.º teste) |
| Tarifas dos brokers | Não há acesso pela API (cada chave só vê a sua tarifa); no Rentals existe exportar/importar preços por ficheiro | Módulo de preços: usar os ficheiros de exportação/importação |
| Password | Mudam-na na passagem à conta real e enviam a nova por SMS ou WhatsApp | — |

## Bloqueios e custos
1. **IP fixo do servidor** — o Way2Rentals só aceita pedidos de IPs na lista branca. Sem servidor não há testes reais. O ambiente onde desenvolvo não tem IP fixo nem acesso a esta API.
2. ✅ **Chave da API: 200 € + IVA, pagamento único** — autorizada a 11/12/2026; fatura emitida.
3. ✅ Decisões: tarifa "Online" (a do site), sem agência, pagamento no levantamento.

## Segurança
- As credenciais circularam por email em texto simples. Depois de o servidor estar a funcionar, pedir ao Way2Rentals que **mude a password** e enviar a nova diretamente para o servidor (não por email).
- Uma única chave dá acesso a tudo, incluindo cancelar. O GoDrive AI só usa: consultar, criar, confirmar e consultar reserva. O cancelamento só é usado para anular uma reserva acabada de criar, quando o preço sobe.
- Durante os testes, as reservas só são confirmadas para os emails de teste (`RENTALS_TEST_CUSTOMER_EMAILS`), mesmo na réplica.

## Próximos passos
1. GoDrive: decisões + autorização (chave e servidor).
2. Criar o servidor na UE com IP fixo → enviar o IP ao Way2Rentals.
3. Receber o `rent_id` da réplica → primeiros testes só de leitura (estações, grupos, preços) → comparar preços com o site/backoffice.
4. Reservas fictícias na réplica, uma a uma, verificadas no backoffice.
5. Passagem à conta real (rent_id 345) com nova password (enviada por SMS/WhatsApp) e arranque controlado.
