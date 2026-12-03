import { useEffect, useState } from "react";
import type { TransformStep } from "@floem/client";
import { useClient, toUiError } from "../api";
import { useDocument } from "../document";

export function useStepSchema(table: string, preceding: TransformStep[], enabled = true) {
  const client = useClient(), {doc} = useDocument();
  const recipe = JSON.stringify(preceding);
  const scope = JSON.stringify([doc?.id,doc?.revision,table,recipe]);
  const [result,setResult] = useState<{scope:string; columns:string[]; error?:string}>();
  useEffect(() => {
    if (!enabled) return;
    let active = true;
    let finished = false;
    const id = crypto.randomUUID();
    client.transformPreview(table,JSON.parse(recipe),null,1,id).then(r => {
      if (active) setResult({scope,columns:r.error ? [] : r.columns.map(c => c.name),error:r.error?.message});
    }).catch(e => {if (active) setResult({scope,columns:[],error:toUiError(e).message});})
      .finally(() => {finished = true;});
    return () => {active=false; if (!finished) void client.cancelTransform(id).catch(() => {});};
  },[client,table,recipe,scope,enabled]);
  const current = enabled && result?.scope === scope ? result : undefined;
  return {scope,schema:current && !current.error ? [{name:"input",columns:current.columns}] : [],error:current?.error};
}
