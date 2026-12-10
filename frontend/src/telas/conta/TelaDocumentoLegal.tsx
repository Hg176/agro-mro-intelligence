/**
 * Termos de uso (/termos) e Política de privacidade (/privacidade).
 * O texto vem do advogado (LGPD): enquanto não chega, a página diz que está em revisão e o
 * cadastro aberto fica fechado no backend (CADASTRO_ABERTO exige TERMOS_VERSAO). Quando o texto
 * chegar, ele entra aqui e a versão publicada vai para TERMOS_VERSAO no .env.
 */
import { CascaConta } from "./CascaConta";

const DOCUMENTOS = {
  termos: { rotulo: "TERMOS DE USO", titulo: "Termos de uso" },
  privacidade: { rotulo: "PRIVACIDADE", titulo: "Política de privacidade" },
} as const;

export default function TelaDocumentoLegal({ tipo }: { tipo: keyof typeof DOCUMENTOS }) {
  const doc = DOCUMENTOS[tipo];
  return (
    <CascaConta
      rotulo={doc.rotulo}
      titulo={doc.titulo}
      descricao="Este documento está em revisão jurídica e será publicado antes da abertura do cadastro."
    >
      <p className="m-0 text-corpo-m text-tinta-600">
        Dúvidas sobre seus dados? Fale com o suporte pelo e-mail informado no site.
      </p>
    </CascaConta>
  );
}
