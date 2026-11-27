# Biblioteca Referencial

Biblioteca de PDFs com suas anotações extraídas, busca sem acentos e (nos próximos marcos) destaques sugeridos pela IA com citação literal verificada.

## Colocar no ar (gratuito): Supabase + Render

Tempo estimado: 30 minutos. Você precisa de contas gratuitas no **GitHub**, no **Supabase** e no **Render**.

### 1. GitHub
1. Crie uma conta em github.com (se não tiver).
2. Crie um repositório **privado** chamado `biblioteca-tese` e envie este projeto para ele.

### 2. Supabase (banco + armazenamento de PDFs)
1. Em supabase.com, crie um projeto (região **South America (São Paulo)**). Anote a senha do banco.
2. **Storage → New bucket**: nome `pdfs`, **Public: desligado**, limite de arquivo 50 MB, tipo permitido `application/pdf`.
3. **Project Settings → Data API**: se possível, desative a Data API (a aplicação não usa). Mesmo ligada, a migração deixa todas as tabelas invisíveis para ela.
4. Copie:
   - **Connect → Session pooler**: a URI de conexão. Troque `postgresql://` por `postgresql+psycopg://` e coloque sua senha → este é o `DATABASE_URL`.
   - **Project Settings → API**: a **Project URL** (`SUPABASE_URL`) e a chave **service_role / secret** (`SUPABASE_SERVICE_KEY`). Essa chave é secreta: só vai no Render, nunca no código.

### 3. Render (servidor)
1. Em render.com, **New → Blueprint**, conecte o repositório. O arquivo `render.yaml` já descreve o serviço gratuito.
2. Preencha as variáveis pedidas:
   - `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` (do passo 2)
   - `PUBLIC_URL`: o endereço que o Render mostrar (ex.: `https://biblioteca-tese.onrender.com`)
   - `INITIAL_USER_EMAIL`: seu e-mail de login
   - `INITIAL_USER_PASSWORD`: sua senha (mín. 12 caracteres)
3. Aguarde o deploy e acesse o endereço. Entre com seu e-mail e senha.
4. **Depois do primeiro login, apague `INITIAL_USER_PASSWORD`** nas variáveis do Render (a senha já está guardada com hash no banco).

Atualizações: cada envio (`git push`) para o GitHub publica de novo automaticamente.

## Sobre as anotações feitas no Google Drive

| Como você marcou | Fica dentro do PDF? | O que a plataforma importa |
|---|---|---|
| Marca-texto/caneta no app **Android** do Drive ("Anotar") | Sim (como traço à mão) | Traço largo/translúcido → "Marca-texto à mão" com o texto sob o traço; traço fino → "Desenho à mão" |
| **Comentários** do Drive (navegador ou celular) | **Não**, ficam no Drive | Não aparecem no PDF baixado. Podem ser importados numa etapa futura pela API do Google Drive |
| Destaques/comentários feitos em leitores de PDF (Adobe, Xodo, Foxit, Preview…) | Sim | Destaque, sublinhado, nota, comentário, respostas, cor, data |

Para testar com um arquivo seu: baixe o PDF do Drive (**Fazer download**) e importe aqui.

## Desenvolvimento

Ver `CLAUDE.md` (comandos, arquitetura, convenções e decisões).
