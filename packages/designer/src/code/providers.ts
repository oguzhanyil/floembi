import * as m from "monaco-editor/editor/editor.api.js";
import { DAX_FUNCTIONS } from "./fdx";
import type { EditorProps } from "./index";

// Monaco calls providers by language. Only the requesting buffer supplies its schema.
export const contexts = new WeakMap<m.editor.ITextModel, () => EditorProps>();
const sqlWords = "SELECT DISTINCT AS FROM WHERE GROUP BY HAVING ORDER BY ASC DESC LIMIT OFFSET AND OR NOT IS NULL IN BETWEEN LIKE ILIKE CASE WHEN THEN ELSE END TRUE FALSE".split(" ");
const sqlFns = "COUNT SUM AVG MIN MAX ROUND ABS COALESCE NULLIF UPPER LOWER TRIM LENGTH CAST TRY_CAST".split(" ");
// Row predicates use MeasureCompiler.row. Measure references stay discoverable with their context.
const rowFunctions = new Set("RELATED BLANK DIVIDE IF SWITCH ISBLANK COALESCE AND OR NOT USERPRINCIPALNAME USERNAME ABS ROUND YEAR MONTH DAY UPPER LOWER DATE TODAY LEN LEFT RIGHT MID TRIM INT MOD CONCATENATE".split(" "));
const K = m.languages.CompletionItemKind;
const quoteSql = (s: string) => '"' + s.replaceAll('"', '""') + '"';
const quoteTable = (s: string) => /^[\p{L}_][\p{L}\d_]*$/u.test(s) ? s : "'" + s.replaceAll("'", "''") + "'";
const bracket = (s: string) => "[" + s.replaceAll("]", "]]") + "]";
const snippet = m.languages.CompletionItemInsertTextRule.InsertAsSnippet;

function complete(model: m.editor.ITextModel, pos: m.Position) {
  const ctx = contexts.get(model)?.();
  if (!ctx || ctx.readOnly) return {suggestions:[]};
  const tables = ctx.schema ?? [];
  const line = model.getLineContent(pos.lineNumber);
  const left = line.slice(0, pos.column - 1), right = line.slice(pos.column - 1);
  const word = model.getWordUntilPosition(pos);
  let start = word.startColumn, end = pos.column;
  let filterPrefix = "";
  const items: m.languages.CompletionItem[] = [];
  const add = (label: string, kind: m.languages.CompletionItemKind, insertText = label, detail?: string, asSnippet = false, documentation?: string) =>
    items.push({label, kind, insertText, detail, documentation, filterText:filterPrefix+label, range:new m.Range(pos.lineNumber,start,pos.lineNumber,end),
      insertTextRules:asSnippet ? snippet : undefined,
      command:documentation ? {id:"editor.action.triggerParameterHints",title:"Parametreler"} : undefined});
  if (ctx.dialect === "prepare" || ctx.dialect === "expert") {
    const quoted = /(?:^|[\s.(,])"([^"]*)$/.exec(left);
    if (quoted) {filterPrefix = '"' ; start = pos.column - quoted[1].length - 1; if (right.startsWith('"')) end++;}
    const prefix = left.slice(0,start-1);
    const from = /\b(?:FROM|JOIN)\s*$/i.test(prefix);
    const qualifier = /(?:"([^"]+)"|([\p{L}\d_]+))\.$/u.exec(prefix);
    let owner = qualifier && (qualifier[1] || qualifier[2]).toLowerCase();
    if (owner && !tables.some(t => t.name.toLowerCase() === owner)) {
      // Only bind aliases back to a table in the authorized schema.
      const sources = /\b(?:FROM|JOIN)\s+(?:"((?:[^"]|"")+)"|([\p{L}\d_]+))\s+(?:AS\s+)?(?:"([^"]+)"|([\p{L}\d_]+))/giu;
      for (const source of model.getValue().matchAll(sources)) {
        if ((source[3] || source[4]).toLowerCase() === owner) {
          owner = (source[1] || source[2]).replaceAll('""','"').toLowerCase();
          break;
        }
      }
    }
    if (!qualifier && !quoted && !from) {
      for (const w of sqlWords) add(w,K.Keyword);
      if (ctx.dialect === "expert") for (const w of ["JOIN","ON"]) add(w,K.Keyword);
      for (const f of sqlFns) add(f,K.Function,f+"($0)",undefined,true);
    }
    for (const table of tables) {
      if (!qualifier) add(table.name,K.Struct,quoteSql(table.name),"Tablo");
      if (!from && (!qualifier || table.name.toLowerCase() === owner))
        for (const col of table.columns) add(col,K.Field,quoteSql(col),table.name);
    }
  } else if (ctx.dialect === "python") {
    const member = /\b(pc|batch)\.\w*$/.exec(left);
    const field = /batch\[(["']?)([^'"\]]*)$/.exec(left);
    if (field) {
      start = pos.column - field[0].length;
      filterPrefix = "batch["+field[1];
      end += /^["']?\]/.exec(right)?.[0].length ?? 0;
    }
    if (!member && !field) add("transform(batch)",K.Snippet,"def transform(batch):\n    ${0:return batch}","Arrow dönüşümü",true);
    if (!field) for (const [owner, names] of [["pc", ctx.operations?.pc ?? []],["batch", ctx.operations?.batch ?? []]] as const) {
      if (!member || owner === member[1]) for (const name of names)
        add(member ? name : owner+"."+name,K.Method,(member ? "" : owner+".")+name+"($0)",owner,true);
    }
    if (!member) for (const col of tables.flatMap(t => t.columns)) add(col,K.Field,"batch["+JSON.stringify(col)+"]","Arrow sütunu");
  } else if (ctx.dialect === "fdx" || ctx.dialect === "rls") {
    const field = /(?:('(?:[^']|'')+'|[\p{L}_][\p{L}\d_]*)\s*)?\[([^\]]*)$/u.exec(left);
    if (field) {
      start = pos.column - field[2].length - 1;
      filterPrefix = "[";
      if (right.startsWith("]")) end++;
    } else {
      for (const [name, signature, doc] of DAX_FUNCTIONS.filter(([n]) => ctx.dialect !== "rls" || rowFunctions.has(n)))
        add(name,K.Function,name+"($0)",signature,true,doc);
    }
    const owner = field?.[1]?.replace(/^'|'$/g,"").replaceAll("''","'").toLowerCase();
    for (const t of tables) {
      if (owner && t.name.toLowerCase() !== owner) continue;
      if (!field) add(t.name,K.Struct,quoteTable(t.name),"Tablo");
      for (const col of t.columns) {
        const local = owner || ctx.dialect === "rls" && t.name === ctx.table;
        if (field && !local) continue;
        add(col,K.Field,(local ? "" : quoteTable(t.name))+bracket(col),t.name);
      }
      if (!owner) for (const measure of t.measures ?? []) {
        const detail = ctx.dialect === "rls" ? "Ölçü · FDX hesaplarında kullanılır. RLS için sütun seçin." : "Ölçü · "+t.name;
        add(measure,K.Value,bracket(measure),detail);
      }
    }
  }
  return {suggestions:items};
}
for (const lang of ["sql","python","msdax"]) m.languages.registerCompletionItemProvider(lang,{
  triggerCharacters:lang === "msdax" ? ["["] : lang === "python" ? [".","["] : ["."],
  provideCompletionItems:complete
});
m.languages.registerHoverProvider("msdax", {provideHover(model,pos) {
  const name = model.getWordAtPosition(pos)?.word.toUpperCase();
  const fn = DAX_FUNCTIONS.find(([n]) => n === name);
  return fn && {contents:[{value:fn[1].replaceAll("<","\\<")},{value:fn[2]}]};
}});
m.languages.registerSignatureHelpProvider("msdax", {
  signatureHelpTriggerCharacters:["(",",",";"], signatureHelpRetriggerCharacters:[",",";"],
  provideSignatureHelp(model,pos) {
    const text = model.getValueInRange(new m.Range(1,1,pos.lineNumber,pos.column));
    const stack: {name:string; parameter:number}[] = [];
    const tokens = /"(?:[^"]|"")*"|'(?:[^']|'')*'|\[(?:[^\]]|\]\])*\]|([a-z_]\w*)?\s*\(|\)|[,;]/gi;
    for (const token of text.matchAll(tokens)) {
      if (token[0].endsWith("(")) stack.push({name:token[1]?.toUpperCase() ?? "",parameter:0});
      else if (token[0] === ")") stack.pop();
      else if (/^[,;]$/.test(token[0]) && stack.length) stack[stack.length-1].parameter++;
    }
    const call = stack.at(-1);
    const fn = DAX_FUNCTIONS.find(([n]) => n === call?.name);
    if (!fn || !call) return;
    const parameters = fn[1].slice(fn[0].length+1,-1).split(",").filter(Boolean).map(p => ({label:p.trim()}));
    return {value:{activeSignature:0,activeParameter:Math.min(call.parameter,Math.max(0,parameters.length-1)),
      signatures:[{label:fn[1],documentation:fn[2],parameters}]},dispose(){}};
  }
});
