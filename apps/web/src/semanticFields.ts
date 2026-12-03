import type {ExploreFields,FieldRef,ValueRef} from "@floem/client";

export function semanticFields(fields?:ExploreFields) {
  const columns=fields?.tables.flatMap(t=>t.columns.map(c=>{
    const field:FieldRef={table:t.name,column:c.name};
    return {...field,field,key:JSON.stringify(field),type:c.type,label:t.name+"["+c.name+"]"};
  }))??[];
  const dates=columns.filter(c=>c.type==="date"||c.type==="datetime");
  const metrics:{key:string;label:string;value:ValueRef}[]=[];
  for(const table of fields?.tables??[])for(const measure of table.measures){
    const value:ValueRef={measure};
    metrics.push({value,key:JSON.stringify(value),label:table.name+" · "+measure});
  }
  for(const column of columns.filter(c=>["int32","int64","double","decimal"].includes(c.type))){
    const value:ValueRef={...column.field,agg:"sum"};
    metrics.push({value,key:JSON.stringify(value),label:"Toplam · "+column.label});
  }
  return {columns,dates,metrics};
}
