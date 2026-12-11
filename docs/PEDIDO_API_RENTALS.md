# Pedido técnico ao fornecedor do software Rentals

> **Como usar:** copie o texto abaixo para um email dirigido ao suporte/comercial do fornecedor do Rentals.
> Antes de enviar, preencha os campos entre [ ].

---

**Assunto:** GoDrive Rent-a-Car — pedido de acesso e documentação da API do Rentals

Exmos. Senhores,

A GoDrive Rent-a-Car ([NIF], cliente do Rentals desde [ano]) está a desenvolver uma central de atendimento comercial própria (telefone, WhatsApp e website) que precisa de consultar e criar reservas diretamente no Rentals, em tempo real.

Solicitamos, por isso, a seguinte informação e acessos:

**1. Documentação e ambiente**
- Documentação técnica completa da API (REST, SOAP/OTA XML ou outra), incluindo formatos de pedido/resposta e códigos de erro.
- Acesso a um **ambiente de testes (sandbox)** com dados fictícios, separado da produção.
- Credenciais de teste e, mais tarde, de produção (chave de API, OAuth ou outro método), com indicação de como as renovar/revogar.
- Limites de utilização (pedidos por segundo/minuto) e eventuais custos de utilização da API.
- Horário e contacto de suporte técnico para integrações; SLA de disponibilidade.

**2. Operações de que precisamos (indicar, para cada uma, se existe e como funciona)**
| # | Operação | Obrigatória |
|---|---|---|
| 1 | Listar estações (morada, horários, coordenadas) | Sim |
| 2 | Listar categorias/grupos de viaturas (descrição, lugares, caixa, bagagem, fotografia) | Sim |
| 3 | Consultar disponibilidade por estação de levantamento/devolução, data e hora | Sim |
| 4 | Obter o **preço total real** (tarifa, taxas, extras, taxa de devolução noutra estação, fora de horas) | Sim |
| 5 | Consultar condições comerciais, serviços adicionais, seguros, cauções e franquias | Sim |
| 6 | Criar cliente | Sim |
| 7 | Criar reserva e obter a referência de confirmação | Sim |
| 8 | Consultar reserva existente | Sim |
| 9 | Alterar reserva | Desejável |
| 10 | Prolongar aluguer | Desejável |
| 11 | Cancelar reserva | Desejável |
| 12 | Gerar link de pagamento / pré-autorização (se o Rentals tiver integração com pagamentos) | Desejável |
| 13 | Notificações (webhooks) quando uma reserva é alterada/cancelada | Desejável |

**3. Questões específicas**
- A criação de reservas aceita uma **chave de idempotência** (para garantir que um pedido repetido não cria duas reservas)? Se não, qual o mecanismo recomendado para evitar duplicados?
- É possível obter uma cotação com identificador próprio e validade, e criar a reserva a partir dessa cotação?
- As reservas criadas pela API podem ser identificadas com uma origem própria (ex.: "GoDrive AI — WhatsApp"), para efeitos de relatório?
- Os preços devolvidos incluem IVA? Em que moeda e com que arredondamento?
- Existe ambiente separado para testes e produção, com dados isolados?
- Onde ficam alojados os dados (UE?) e existe acordo de subcontratação (RGPD, art. 28.º) aplicável ao acesso por API?

Agradecemos uma resposta com a documentação e a indicação dos custos eventualmente associados.

Com os melhores cumprimentos,
[Nome] — [Cargo]
GoDrive Rent-a-Car · [telefone] · [email]

---

**Nota interna:** Na pesquisa feita a 07/12/2026 não foi possível identificar com certeza qual é o produto "Rentals" usado pela GoDrive (há vários softwares portugueses de gestão de rent-a-car com nomes parecidos, por exemplo o Way2Rentals). Confirmar o nome exato e o site do fornecedor antes de enviar.
