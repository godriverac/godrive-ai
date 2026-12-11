# Pagamentos por link — Reduniq

> **Fase atual (decisão de 11/12/2026): sem pagamento antecipado.** O assistente cria a reserva no Way2Rentals ao preço de pagamento no levantamento e o sistema envia o **email de confirmação** ao cliente (texto editável no painel). O processo de link Reduniq descrito abaixo está programado e testado, mas **desligado**. Liga-se mais tarde em Configuração → "Links de pagamento", mudando também `W2R_PAY_ON_ARRIVAL=false`.

**Decisões da GoDrive (11/12/2026):** fornecedor **Reduniq** (já usado pela GoDrive); **pagamento total**; reservas não pagas podem ser **anuladas ao fim de 48 h**.

## Como funciona agora (fase 1 — link criado à mão)
O Pay by Link da Reduniq é usado a partir da plataforma deles, sem integração técnica. Não encontrámos documentação pública de uma API para criar links automaticamente.

1. O assistente cria e confirma a reserva no Way2Rentals. Diz ao cliente que vai receber um link de pagamento seguro e qual é o prazo.
2. A reserva aparece no painel, em **Pagamentos**, com o valor e o prazo.
3. O colega cria o link na plataforma Reduniq com esse valor e cola-o no painel → **Enviar**. O cliente recebe-o na conversa (WhatsApp ou chat). Nas chamadas telefónicas, o link tem de ser enviado por email ou SMS.
4. Quando a Reduniq confirmar o pagamento, o colega indica a referência da transação → **Pago**. O pagamento fica registado no Way2Rentals e o cliente recebe a confirmação.
5. Se o prazo passar sem pagamento, o estado muda para "Prazo expirado" e um **gestor** pode anular a reserva com um clique. Não há anulação automática.

**Prazo:** 48 h (configurável). Se o levantamento for antes disso, o prazo termina 3 h antes do levantamento, com um mínimo de 1 h para pagar.

O assistente nunca pede nem vê dados de cartão: o cliente paga na página segura da Reduniq.

## Fase 2 — automático (depende da Reduniq)
Com uma API da Reduniq, o sistema cria o link sozinho e recebe o aviso de pagamento, sem intervenção do colega. Perguntas a fazer à Reduniq (gestor de conta):
1. Existe uma API para criar links de pagamento (Pay by Link / gateway e-commerce)? Pedimos a documentação e um ambiente de testes.
2. A Reduniq pode avisar automaticamente o nosso sistema quando um pagamento é feito (notificação/webhook)?
3. É possível definir a validade do link e uma referência nossa (número da reserva)?
4. Que meios de pagamento ficam disponíveis (cartão, MB Way, Apple/Google Pay) e com que comissões?
5. Que credenciais são necessárias e como se renovam?

## A validar
- **Way2Rentals (respondido a 11/12/2026):** o pagamento regista-se com `booking/addPayment` (programado). Faltam os ids do tipo e do modo de pagamento (Reduniq), que se consultam no 1.º teste com `getPaymentTypes`/`getPaymentModes`. Se falhar, o painel avisa para registar o pagamento manualmente.
- **WhatsApp fora das 24 h:** se o cliente não responder durante mais de 24 h, um lembrete de pagamento exige um modelo de mensagem aprovado pela Meta (≈ 0,0142 € por mensagem). Fica para depois.
