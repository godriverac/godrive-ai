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

## Diferenças entre a documentação e o email (a confirmar com o Way2Rentals)
- **Origem da reserva:** o suporte diz que é aceite (ex.: "GoDrive AI — WhatsApp"), mas o campo não aparece na documentação de `createBookingMinified`. Por agora usamos `voucher` (referência GDAI-…) e `observations`. Falta saber o nome do campo.
- **Formato do corpo dos pedidos:** a documentação mostra JSON num exemplo e "objetos JSON" em campos de texto noutros. O código suporta os dois (`W2R_BODY_FORMAT`); confirma-se no primeiro pedido real.
- **Ambiente de testes:** o email fala numa réplica da base de dados, mas o `rent_id` de desenvolvimento ainda "está a indicar". Só testamos depois de o recebermos.

## Bloqueios e custos
1. **IP fixo do servidor** — o Way2Rentals só aceita pedidos de IPs na lista branca. Sem servidor não há testes reais. O ambiente onde desenvolvo não tem IP fixo nem acesso a esta API.
2. **Chave da API: 200 € + IVA**. O email não diz se é um pagamento único ou periódico (a confirmar). Precisa de autorização.
3. **Decisões da GoDrive** (pedidas pelo Way2Rentals): a tarifa a associar à chave e se as reservas ficam ligadas a alguma agência.

## Segurança
- As credenciais circularam por email em texto simples. Depois de o servidor estar a funcionar, pedir ao Way2Rentals que **mude a password** e enviar a nova diretamente para o servidor (não por email).
- Uma única chave dá acesso a tudo, incluindo cancelar. O GoDrive AI só usa: consultar, criar, confirmar e consultar reserva. O cancelamento só é usado para anular uma reserva acabada de criar, quando o preço sobe.
- Durante os testes, as reservas só são confirmadas para os emails de teste (`RENTALS_TEST_CUSTOMER_EMAILS`), mesmo na réplica.

## Próximos passos
1. GoDrive: decisões + autorização (chave e servidor).
2. Criar o servidor na UE com IP fixo → enviar o IP ao Way2Rentals.
3. Receber o `rent_id` da réplica → primeiros testes só de leitura (estações, grupos, preços) → comparar preços com o site/backoffice.
4. Reservas fictícias na réplica, uma a uma, verificadas no backoffice.
5. Passagem à conta real (rent_id 352) com arranque controlado.
