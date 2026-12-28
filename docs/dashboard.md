# Painel de observabilidade (v1.0.0)

**Escopo:** perfil público. A coleta não é auditoria integral da conta, não prova autoria humana nem rastreia atividades privadas.

## Fonte e métricas

- REST API: [repositórios](https://docs.github.com/en/rest/repos/repos), [issues e PRs](https://docs.github.com/en/rest/search/search), [milestones](https://docs.github.com/en/rest/issues/milestones), [releases](https://docs.github.com/en/rest/releases/releases), [Actions](https://docs.github.com/en/rest/actions/workflow-runs), [Projects](https://docs.github.com/en/rest/projects/projects), [eventos públicos](https://docs.github.com/en/rest/activity/events).
- Busca de issues/PRs usa `is:public`; revisados/comentados são contagens de itens distintos, não de ações individuais. Eventos públicos são limitados a 30 dias e 300 registros, sujeitos a atraso.
- Só entram repositórios explicitamente públicos do titular. Projetos: endpoint público sem token, apenas objetos marcados como públicos. Não se coletam itens de projetos privados nem seus textos.
- Execuções CI dos repositórios públicos próprios desde 30 dias atrás (granularidade de data UTC); falhas e sucessos são conclusões da API, não garantias sobre qualidade. Paginação limitada a 1000 registros por consulta; limite excedido, erros ou resultados de busca incompletos aparecem como N/D. GitHub pode impor limites adicionais.
- Não há acesso a tráfego/clones/visitantes, logs administrativos ou dados privados. Logs brutos de jobs e corpos de comentários não são persistidos. Logs da coleta registram caminho e status HTTP, sem token ou resposta bruta.
- O histórico Git registra relatórios públicos no momento da coleta; não é backup de repositórios e não apaga automaticamente registros antigos se algo deixar de ser público. O painel liga ao histórico e aos logs nativos de Actions. A atualização é atribuída ao bot GitHub Actions, não ao titular.

## Reprodução

```sh
python3 -m unittest discover -s tests -v
python3 scripts/dashboard.py --user aloisiocosta-professor --output output
```

Python 3, biblioteca padrão. Sem dependências pagas; o token efêmero do workflow aumenta os limites de leitura e escreve exclusivamente na branch `dashboard-data`. Projects é consultado anonimamente. Se API pública rejeitar uma consulta, o indicador fica N/D. A falha na listagem principal interrompe a coleta e conserva o último relatório.

## Agendamento

Todos os dias às 06:17 BRT (09:17 UTC), além de execução manual e push na main. O GitHub pode atrasar execuções agendadas e desativá-las após inatividade prolongada. A branch de dados contém arquivos em `dashboard/` e o histórico diário é o histórico de commits. A main não recebe os commits automáticos de dados. Alterações de código via PR e revisão; pull requests não publicam dados. O README usa SVG gerado e links para relatório/JSON. O cache de imagens do GitHub pode atrasar a atualização visual. A data da coleta está dentro da imagem.
