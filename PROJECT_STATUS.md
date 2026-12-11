# GoDrive AI — Estado do projeto

**Última atualização:** 11/12/2026 (tarde) · **Sessão 5 — respostas do Way2Rentals aplicadas**
**Resumo:** Dois módulos. (1) Central de reservas com IA: núcleo construído e testado. **O WhatsApp avança primeiro, em modo pedidos de orçamento**, para a campanha de janeiro. (2) **Gestão diária de preços** (Porto Aeroporto): demonstração funcional publicada com os 6 brokers reais e preços fictícios; falta a ligação a dados e sistemas reais.

---

## Módulo 2 — Gestão diária de preços

- **Fase atual: só leitura** (decisão de 07/12/2026). A aplicação recomenda; o colaborador altera à mão — DiscoverCars no backoffice (sem ligação ao Rentals), os restantes no Rentals via API (confirmar quais). O ciclo diário produz a lista "Preços a corrigir hoje" com o local de alteração.
- **Demonstração v0.3:** https://claude.ai/artifact/AhifVZLPM8c72DNqnYv9s5 — DiscoverCars, Zest Car Rental, Enjoy Travel, Rentcars, Localrent e EconomyBookings, com preços fictícios. Separador **Posicionamento** (novo, pedido pela GoDrive): escolher datas → grelha da posição da GoDrive por broker e data, resumo "datas no top 3", gráfico de preços face ao 1.º e 3.º concorrente, ação individual por broker ou data (com aviso de tarifa partilhada e desfazer).
- **Documentação completa:** `docs/PRECOS.md` (escolhas técnicas, regras, fichas por broker, custos, pedido para o piloto).
- **Código:** pasta `precos/` (motor `src/engine.js` em JavaScript, partilhado entre navegador e servidor; `npm test` → 25 testes aprovados; `npm run build` → `dist/index.html`). Pacote entregue: `godrive-precos-v0.3.zip`.
- **Testado no navegador:** posicionamento, simulação (pontos 1a–1h), ciclo diário, regras, brokers e testes; telemóvel (390 px) e computador, sem erros.

**Brokers (lista recebida a 07/12/2026):** verificação diária em DiscoverCars, Zest, Enjoy Travel e Rentcars. Localrent na cobertura diária, mas a consulta de preços está por validar (conta como importação manual). EconomyBookings em stop-sell: só monitorizar a reativação, correções bloqueadas. Rentcars: identificar a oferta pelo código "Go Drive" (≠ Drive&Go) — implementado e testado.

| Fase | Estado |
|---|---|
| Demonstração (posicionamento, simulação, regras, ciclo diário, relatório, email, CSV) | ✅ Concluída |
| Fonte autorizada de preços públicos | ⛔ Pendente: API de parceiro DiscoverCars ou fornecedor de dados; por identificar para os outros 5 |
| Ler/alterar tarifas no Way2Rentals | ⛔ Confirmado pelo Way2Rentals (11/12): a API não dá acesso às tarifas dos brokers (cada chave só vê a sua). **Alternativa:** no Rentals, cada tarifa permite exportar/importar preços por ficheiro — a aplicação de preços pode gerar o ficheiro de importação com as correções |
| Serviço agendado + vigilância (Healthchecks.io) | ⏳ Depende do servidor UE (partilhado com o módulo 1) |
| Piloto real DiscoverCars | ⏳ Depende dos três pontos acima |

**Intervenção necessária da GoDrive (módulo 2):** responder ao resto do pedido da secção 7 de `docs/PRECOS.md` (como as tarifas chegam a cada broker, exemplo da pesquisa manual, regras e limites, acesso ao sistema de tarifas, autorização da fonte de preços, hora do ciclo e destinatários).

---

## Módulo 1 — Central de reservas com IA

> **Prioridade atual (08/12/2026): o WhatsApp avança primeiro**, a tempo da campanha de janeiro, em **modo pedidos de orçamento** (`RENTALS_MODE=off`). O assistente responde a dúvidas e recolhe pedidos qualificados, mas nunca dá preços. Os pedidos aparecem no painel em "Pedidos de orçamento" e um colega envia o preço. A origem em anúncios Click-to-WhatsApp fica registada. Se um colega responder pela app (coexistência), o assistente para nessa conversa. Plano, passos e custos em `docs/WHATSAPP_ARRANQUE.md`.

### Como retomar noutra sessão
1. Ler este ficheiro, `docs/ARQUITETURA.md`, `docs/WHATSAPP_ARRANQUE.md` e `docs/WAY2RENTALS.md`.
2. `pip install -r requirements.txt` e `python -m pytest -q` (deve dar 64 testes aprovados).
3. Demonstração local: `python scripts/seed_demo.py` e depois `uvicorn app.main:app`. Abrir `http://localhost:8000/admin` (credenciais em `BOOTSTRAP_ADMIN_*` no `.env`). Para ver o modo pedidos de orçamento: `RENTALS_MODE=off`.

### Fases
| Fase | Estado |
|---|---|
| 1 — Arquitetura e preparação | ✅ Concluída |
| 2 — Motor central de IA | ✅ Concluída e testada com IA simulada · ⏳ falta testar com a IA real (precisa de chave) |
| 3 — Integração Rentals | ✅ Simulação · ✅ modo pedidos de orçamento · ✅ **Way2Rentals programado segundo a documentação v2.0 e testado contra uma imitação da API** (`app/rentals/way2rentals.py`, `docs/WAY2RENTALS.md`) · ⛔ teste real bloqueado: falta servidor com IP fixo, IP na lista branca, rent_id da réplica, chave paga e decisões da GoDrive |
| 4 — WhatsApp | 🚀 **Prioridade.** ✅ Código, modo pedidos de orçamento, origem em anúncios e pausa quando um colega responde pela app — testados · ⏳ falta a chave da IA, o servidor e a conta Meta · ⏳ mensagens de voz por fazer |
| 5 — Telefone | ✅ Ligação "Custom LLM" e eventos de fim de chamada · ⏳ falta a conta Vapi, o número e a transferência real |
| 6 — Painel | ✅ Concluído (+ "Pedidos de orçamento", origem das conversas e **"Pagamentos"**) |
| 7 — Testes | 🟡 64 testes automáticos aprovados · faltam testes com serviços reais, idiomas por voz e carga |
| 8 — Produção | ⏳ Por iniciar |

### Lista de prioridades (definida a 11/12/2026 — fazemos ponto a ponto)
1. ✅ Decisões Way2Rentals (11/12): tarifa "Online" (a do website); **sem agência** (o Way2Rentals esclareceu que "Online" é a tarifa, não uma agência, e recomenda não usar agência porque a fatura iria para ela); pagamento no levantamento (`poa=1`); chave API autorizada (200 € + IVA, **pagamento único**, fatura enviada para contabilidade@gruponortecar.com); email de teste = email pessoal do João (configurar em `RENTALS_TEST_CUSTOMER_EMAILS`). **rent_id de produção = 345** (não 352). Respostas técnicas aplicadas no código: corpo em formulário, extras como lista de ids, origem `source` (5 WhatsApp, 2 Telefone, 6 Site), `addPayment` para pagamentos posteriores, email de confirmação enviado por nós (o do Rentals não sai em reservas por API). Ver `docs/WAY2RENTALS.md`.
2. 🟡 Servidor: ✅ GitHub ligado e código enviado para github.com/godriverac/godrive-ai (11/12) · ✅ Hetzner criado a 11/12: `godrive-ai`, CPX22 (2 vCPU AMD, 4 GB, 80 GB), Falkenstein, Ubuntu 24.04, backups ligados, **IP 128.140.93.130**, 23,89 €/mês + IVA (o plano Cost-Optimized estava indisponível) · ✅ IP enviado ao Way2Rentals para a lista branca (11/12) · ⏳ *Secrets* do GitHub (SERVER_IP, SSH_PRIVATE_KEY, APP_ENV_FILE) — têm de ser colados pela GoDrive no GitHub, porque o acesso do Claude não permite gerir *Secrets*/Actions.
3. ⏳ Verificação da empresa na Meta (começar cedo; demora dias).
4. ⏳ Chave Anthropic.
5. ⏳ Way2Rentals: enviar IP, receber rent_id da réplica, testes reais.
6. ⏳ Email de confirmação (SMTP da GoDrive).
7. ⏳ Conteúdos (condições, estações, FAQ).
8. ⏳ WhatsApp: testes com a equipa + arranque controlado.
9. ⏳ Campanha de janeiro (anúncios Click-to-WhatsApp).
10. ⏳ Depois: telefone, pagamento por link Reduniq.

### Pendente (detalhe)
0. **Arranque do WhatsApp** (`docs/WHATSAPP_ARRANQUE.md`): chave Anthropic → servidor UE → conteúdos → Meta + número → testes com a equipa → arranque controlado → anúncios em janeiro.
1. **Way2Rentals** — respondeu a 10/12/2026 com a documentação e as credenciais (estas ficam só no `.env` do servidor). Vão criar uma réplica para testes. Ligação já programada. Falta: servidor com IP fixo → enviar IP; rent_id da réplica; autorizar a chave (200 € + IVA); decidir a tarifa e a agência (pagamento já decidido: total, por link, com preço pré-pago); confirmar o campo "origem" e o formato do corpo. Ver `docs/WAY2RENTALS.md`. Reservas reais continuam bloqueadas exceto emails de teste.
2. Teste com IA real (`ANTHROPIC_API_KEY`).
3. Alojamento na UE **com IP fixo** (exigência do Way2Rentals) + PostgreSQL + HTTPS (serve os dois módulos). **Escolha: servidor Hetzner Cloud (Alemanha) + GitHub privado com instalação automática.** Ficheiros prontos em `deploy/` e `.github/workflows/deploy.yml` (app + PostgreSQL + HTTPS automático + cópia diária da base de dados + retenção RGPD). Os segredos ficam só nos *Secrets* do GitHub e no servidor.
4. **Pagamentos — fase atual (decisão de 11/12/2026, 11:11): sem pagamento antecipado.** A reserva é criada ao preço de pagamento no levantamento (`W2R_PAY_ON_ARRIVAL=true`) e o sistema envia o **email de confirmação** em 6 idiomas (SMTP da GoDrive; texto editável no painel; estado e botão "Reenviar" em Reservas; falha não bloqueia a reserva). **Para mais tarde (desligado):** Reduniq, pagamento total, reserva anulável se não paga em 48 h. Programado e testado: link criado à mão na Reduniq e colado no painel → enviado ao cliente → "Pago" regista no Way2Rentals; prazo controlado; anulação com um clique por um gestor. Ativar com a funcionalidade "Links de pagamento". Fase 2 (automática) depende de uma API da Reduniq — perguntas em `docs/PAGAMENTOS.md`.
5. Voz no WhatsApp (transcrição) · 6. Telefone real (Vapi + SIP) · 8. Alterar/prolongar reservas · 9. 2FA, monitorização.

### Pontos a validar com as contas reais
- **Email de confirmação:** ✅ resolvido a 11/12/2026 — o email do Rentals só sai quando a reserva é confirmada no próprio Rentals, não por API. O nosso email fica ligado; copiar para o painel o texto usado no Rentals.
- Formato das mensagens enviadas pela app em coexistência (`message_echoes`).
- Se a coexistência funciona com ligação direta à Meta ou exige um parceiro oficial (alternativa: número dedicado).

### Decisões técnicas
Ver `docs/ARQUITETURA.md` (módulo 1) e `docs/PRECOS.md` (módulo 2). O módulo 2 usa JavaScript/Node.js para o motor poder correr igual no navegador e no servidor; partilha o servidor e a base de dados do módulo 1. 08/12/2026: WhatsApp primeiro, em modo pedidos de orçamento.

### Custos previstos
Módulo 1: ver `docs/CUSTOS.md` (fixos ≈ 45–75 €/mês; chamadas ≈ 0,14 USD/min). WhatsApp: IA ≈ 0,03–0,06 USD/conversa; 1.000 respostas de serviço/mês gratuitas; conversas vindas de anúncios gratuitas até 7 dias. Chave API Way2Rentals: 200 € + IVA (por confirmar se é única). Módulo 2: 0 € adicionais de alojamento e vigilância; fonte de preços 0 € a ~99+ USD/mês consoante a opção.

### Intervenções necessárias da GoDrive (módulo 1)
| # | O quê | Custo |
|---|---|---|
| 1 | Conta Anthropic + chave de API | 20–50 USD para começar |
| 2 | Contas GitHub (grátis) e Hetzner Cloud; servidor com IP fixo | ✅ 23,89 €/mês + IVA (CPX22 + backups + IPv4) |
| 3 | Meta Business Suite (acesso de administrador + verificação da empresa) e indicar o número de WhatsApp atual | Por mensagem; 1.000 respostas/mês gratuitas |
| 4 | Condições comerciais, FAQ, estações e horários reais; quem responde aos orçamentos e em que prazo | — |
| 5 | Way2Rentals: autorizar a chave; decidir a tarifa e a agência (pagamento já decidido: total, por link, com preço pré-pago); indicar o email de teste | 200 € + IVA |
| 6 | Conta Vapi + SIP do número atual (fase do telefone) | ≈ 0,14 USD/min |
| 7 | Logótipo e cores oficiais | — |
| 8 | Email: indicar a caixa de envio (ex.: reservas@godrive.pt) e o fornecedor de email (Google Workspace, Microsoft 365...) para criar a palavra-passe de aplicação SMTP | — |
| 9 | (Mais tarde) Reduniq: API de links de pagamento e notificações automáticas | Comissões a confirmar |
