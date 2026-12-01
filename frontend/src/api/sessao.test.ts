/** api/sessao.ts contra o mock (mesmas rotas do backend). */
import { ApiErro } from "@/api/cliente";
import { encerrarSessao, entrar, escolherEspaco, listarEspacos, obterSessao } from "@/api/sessao";

function naPagina(busca: string) {
  history.replaceState(null, "", `/${busca}`);
}

async function erroDe(promessa: Promise<unknown>): Promise<ApiErro> {
  const e = await promessa.catch((x: unknown) => x);
  if (!(e instanceof ApiErro)) throw new Error("esperava ApiErro");
  return e;
}

describe("sessão no mock", () => {
  it("entrar com um espaço já escolhe; /me traz papel e as permissões novas", async () => {
    await expect(entrar("hugo@exemplo.test", "qualquer", false)).resolves.toEqual({
      espacos: [{ id: 1, nome: "Espaço de Hugo", papel: "dono" }],
      espaco_atual_id: 1,
    });
    const sessao = await obterSessao();
    expect(sessao.papel).toBe("dono");
    expect(sessao.tem_outros_espacos).toBe(false);
    expect(sessao.permissoes.editar_fotos).toBe(true);
    expect(sessao.permissoes.gerenciar_espaco).toBe(true);
    await expect(encerrarSessao()).resolves.toBeUndefined();
  });

  it("?login=erro → 401 com a frase do design (sem derrubar a sessão); ?login=bloqueado → 429", async () => {
    naPagina("?login=erro");
    const e401 = await erroDe(entrar("a@exemplo.test", "x", false));
    expect([e401.status, e401.codigo, e401.mensagem]).toEqual([
      401,
      "credenciais_invalidas",
      "E-mail ou senha não conferem. Confira os dois e tente de novo.",
    ]);
    naPagina("?login=bloqueado");
    const e429 = await erroDe(entrar("a@exemplo.test", "x", false));
    expect([e429.codigo, e429.mensagem]).toEqual([
      "muitas_tentativas",
      "Muitas tentativas. Espere 15 minutos e tente de novo.",
    ]);
  });

  it("?espacos=varios: login sem espaço, /me 409 até escolher, depois o papel do espaço", async () => {
    naPagina("?espacos=varios");
    expect((await entrar("a@exemplo.test", "x", true)).espaco_atual_id).toBeNull();
    expect((await erroDe(obterSessao())).codigo).toBe("espaco_nao_escolhido");
    expect((await listarEspacos()).espacos.map((e) => e.nome)).toEqual([
      "Espaço de Hugo",
      "Usina Fictícia Norte",
    ]);
    expect((await erroDe(escolherEspaco(99))).status).toBe(404);
    await escolherEspaco(2);
    const sessao = await obterSessao();
    expect([sessao.papel, sessao.espaco.nome, sessao.tem_outros_espacos]).toEqual([
      "leitura",
      "Usina Fictícia Norte",
      true,
    ]);
    expect(Object.values(sessao.permissoes).some(Boolean)).toBe(false);
  });

  it("?papel=leitura no plano ativo: nenhuma escrita", async () => {
    naPagina("?papel=leitura");
    const sessao = await obterSessao();
    expect(sessao.papel).toBe("leitura");
    expect(Object.values(sessao.permissoes).some(Boolean)).toBe(false);
  });
});
