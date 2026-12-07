/** Estimativa de linhas no navegador (só para o texto de status do envio). */
import { File as FileNode } from "node:buffer";
import { deflateRawSync } from "node:zlib";

import { estimarLinhas, textoDeLinhas } from "./contarLinhas";

const arquivo = (partes: (string | Uint8Array)[], nome: string) =>
  new FileNode(partes, nome) as unknown as File;

/** Zip mínimo (como o de um .xlsx), com entradas comprimidas (deflate) ou guardadas. */
function zip(entradas: Record<string, string>, comprimir = true): Uint8Array {
  const locais: Buffer[] = [];
  const diretorio: Buffer[] = [];
  let deslocamento = 0;
  for (const [nome, texto] of Object.entries(entradas)) {
    const nomeB = Buffer.from(nome);
    const cru = Buffer.from(texto);
    const dados = comprimir ? deflateRawSync(cru) : cru;
    const metodo = comprimir ? 8 : 0;
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(metodo, 8);
    local.writeUInt32LE(dados.length, 18);
    local.writeUInt32LE(cru.length, 22);
    local.writeUInt16LE(nomeB.length, 26);
    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE(metodo, 10);
    central.writeUInt32LE(dados.length, 20);
    central.writeUInt32LE(cru.length, 24);
    central.writeUInt16LE(nomeB.length, 28);
    central.writeUInt32LE(deslocamento, 42);
    locais.push(local, nomeB, dados);
    diretorio.push(central, nomeB);
    deslocamento += 30 + nomeB.length + dados.length;
  }
  const dir = Buffer.concat(diretorio);
  const fim = Buffer.alloc(22);
  fim.writeUInt32LE(0x06054b50, 0);
  fim.writeUInt32LE(dir.length, 12);
  fim.writeUInt32LE(deslocamento, 16);
  return new Uint8Array(Buffer.concat([...locais, dir, fim]));
}

const LIVRO = (ativa: number) => `<?xml version="1.0"?><workbook
  xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <bookViews><workbookView activeTab="${ativa}"/></bookViews>
  <sheets><sheet name="Leia" sheetId="1" r:id="rId1"/><sheet name="Dados" sheetId="2" r:id="rId2"/></sheets>
</workbook>`;
const RELS = `<Relationships>
  <Relationship Id="rId1" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Target="worksheets/sheet2.xml"/>
</Relationships>`;
const linhasXml = (n: number) =>
  Array.from({ length: n }, (_, i) => `<row r="${i + 1}"><c r="A${i + 1}"><v>1</v></c></row>`).join(
    "",
  );
const aba = (n: number, dimensao = true) =>
  `<worksheet>${dimensao ? `<dimension ref="A1:H${n}"/>` : ""}<sheetData>${linhasXml(n)}</sheetData></worksheet>`;

describe("estimarLinhas", () => {
  it(".xlsx: lê o <dimension> da aba ATIVA (a mesma que o backend lê), sem o cabeçalho", async () => {
    const bytes = zip({
      "xl/workbook.xml": LIVRO(1),
      "xl/_rels/workbook.xml.rels": RELS,
      "xl/worksheets/sheet1.xml": aba(4),
      "xl/worksheets/sheet2.xml": aba(1201),
    });
    expect(await estimarLinhas(arquivo([bytes], "Movimentos.xlsx"))).toBe(1200);
  });

  it(".xlsx sem <dimension> (ou guardado sem compressão): conta os <row>", async () => {
    const bytes = zip(
      {
        "xl/workbook.xml": LIVRO(0),
        "xl/_rels/workbook.xml.rels": RELS,
        "xl/worksheets/sheet1.xml": aba(3001, false),
      },
      false,
    );
    expect(await estimarLinhas(arquivo([bytes], "MD.XLSX"))).toBe(3000);
  });

  it(".csv/.txt: conta as quebras de linha, com ou sem \\n no fim", async () => {
    expect(await estimarLinhas(arquivo(["sku;local\n1;A\n2;B\n"], "m.csv"))).toBe(2);
    expect(await estimarLinhas(arquivo(["sku;local\r\n1;A\r\n2;B"], "m.txt"))).toBe(2);
    expect(await estimarLinhas(arquivo([""], "vazio.csv"))).toBe(0);
  });

  it("arquivo estranho não quebra a tela: volta null", async () => {
    expect(await estimarLinhas(arquivo(["não é zip"], "falso.xlsx"))).toBeNull();
    expect(await estimarLinhas(arquivo(["x"], "planilha.ods"))).toBeNull();
  });
});

describe("textoDeLinhas", () => {
  it("exato até 999; a partir de mil, arredonda para a centena com 'cerca de'", () => {
    expect(textoDeLinhas(1)).toBe("1 linha");
    expect(textoDeLinhas(812)).toBe("812 linhas");
    expect(textoDeLinhas(49_312)).toBe("cerca de 49.300 linhas");
  });
});
