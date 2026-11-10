import {EditorView, basicSetup} from 'codemirror';
import {json} from '@codemirror/lang-json';
import {javascript} from '@codemirror/lang-javascript';
import {markdown} from '@codemirror/lang-markdown';
import Quill from 'quill';
import LogicFlow from '@logicflow/core';
import MarkdownIt from 'markdown-it';
import wikilinks from 'markdown-it-wikilinks';
import DOMPurify from 'dompurify';
import {parse, stringify} from 'yaml';
import SwaggerUI from 'swagger-ui-dist/swagger-ui-es-bundle.js';
import Ajv from 'ajv';
import 'swagger-ui-dist/swagger-ui.css';
import 'quill/dist/quill.snow.css';
import '@logicflow/core/dist/index.css';

const markdownEngine=new MarkdownIt({html:false,linkify:true,typographer:true}).use(wikilinks({relativeBaseURL:'#',baseURL:'#',uriSuffix:'',postProcessPagePath:()=> 'K11',htmlAttributes:{class:'note-link'}}));
export function renderMarkdown(value){const document=new DOMParser().parseFromString(DOMPurify.sanitize(markdownEngine.render(value)),'text/html');document.querySelectorAll('.note-link').forEach(link=>link.setAttribute('href','#K11'));return document.body.innerHTML;}
export const markdownTokens=value=>markdownEngine.parse(value,{});
export const parseYaml=value=>parse(value);
export const stringifyYaml=value=>stringify(value);
const schemaValidator=new Ajv({allErrors:true});
export function validateSchema(schema,value){const valid=schemaValidator.validate(schema,value);return {valid,errors:schemaValidator.errors};}
export function apiDocs(container,spec){return SwaggerUI({domNode:container,spec,deepLinking:false,supportedSubmitMethods:[],docExpansion:'list',defaultModelsExpandDepth:1,displayRequestDuration:true});}
export function diagram(container,value,onSelect,onChange){
  const graph=new LogicFlow({container,grid:{size:16,type:'dot'},keyboard:{enabled:true},edgeType:'polyline',history:true,stopScrollGraph:true,stopZoomGraph:true});
  graph.setTheme({rect:{width:154,height:62,radius:10,fill:'#fff',stroke:'#b3cabc'},diamond:{fill:'#fffaf0',stroke:'#c8aa65'},polyline:{stroke:'#91a999'},nodeText:{fontSize:12,color:'#253c30'}});
  graph.render(value);
  graph.on('node:click',({data})=>onSelect(data));
  graph.on('history:change',({data})=>onChange(data));
  return {graph,getValue:()=>graph.getGraphRawData(),destroy:()=>graph.destroy()};
}

export function code(container, value, language, onChange){
  const extensions=[basicSetup,EditorView.lineWrapping,EditorView.contentAttributes.of({'aria-label':'代码与提示词编辑器'}),EditorView.updateListener.of(update=>{if(update.docChanged)onChange(update.state.doc.toString());})];
  extensions.push(language==='json'?json():language==='javascript'?javascript():markdown());
  const view=new EditorView({doc:value,extensions,parent:container});
  return {getText:()=>view.state.doc.toString(),getValue:()=>view.state.doc.toString(),destroy:()=>view.destroy()};
}
export function rich(container,value,onChange){
  const editor=new Quill(container,{theme:'snow',modules:{toolbar:[[{header:[1,2,3,false]}],['bold','italic','underline'],[{list:'ordered'},{list:'bullet'}],['blockquote','link'],['clean']]}});
  if(typeof value==='object')editor.setContents(value);else editor.setText(value);
  editor.root.setAttribute('aria-label','正文编辑器');
  editor.on('text-change',()=>onChange(editor.getText()));
  return {getText:()=>editor.getText(),getValue:()=>editor.getContents(),destroy:()=>{editor.off('text-change');}};
}
export function flow(container,value,onSelect,onChange){
  const graph=new LogicFlow({container,grid:{size:16,type:'dot'},keyboard:{enabled:true},edgeType:'polyline',history:true,stopScrollGraph:true,stopZoomGraph:true});
  graph.setTheme({rect:{stroke:'#8db79e',radius:10,fill:'#fff'},circle:{stroke:'#63a67f',fill:'#eff8f1'},diamond:{stroke:'#c8aa65',fill:'#fffaf0'},polyline:{stroke:'#7c9c88'},nodeText:{fontSize:12,color:'#243d2c'}});
  graph.render(value);
  graph.on('node:click',({data})=>onSelect(data));
  graph.on('history:change',({data})=>{container.closest('main').querySelector('[data-action="flow-undo"]').disabled=!data.undoAble;container.closest('main').querySelector('[data-action="flow-redo"]').disabled=!data.redoAble;onChange();});
  container.closest('main').querySelector('[data-action="flow-undo"]').disabled=true;
  container.closest('main').querySelector('[data-action="flow-redo"]').disabled=true;
  return {graph,getValue:()=>graph.getGraphRawData(),getText:()=>JSON.stringify(graph.getGraphRawData(),null,2),destroy:()=>graph.destroy()};
}
