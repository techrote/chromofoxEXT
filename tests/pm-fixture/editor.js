// Test-only reference editor, not shipped in either extension.
// No dependency on the production projector or insertion state machine.
import {Schema} from "prosemirror-model";
import {EditorState, Selection} from "prosemirror-state";
import {EditorView} from "prosemirror-view";

const schema = new Schema({nodes:{
  doc: {content:"paragraph+"},
  paragraph: {content:"inline*", group:"block", parseDOM:[{tag:"p",preserveWhitespace:"full"}], toDOM(){return ["p",0]}},
  text: {group:"inline"},
  hard_break: {inline:true, group:"inline", selectable:false, parseDOM:[{tag:"br"}], toDOM(){return ["br"]}}
}});
function initialDoc(text) {
  return schema.node("doc",null,text.split("\n").map(line =>
    schema.node("paragraph",null,line ? schema.text(line) : null)));
}
function serialized(doc) {
  return doc.textBetween(0,doc.content.size,"\n",node => node.type.name==="hard_break" ? "\n" : "");
}
let changes=0, transactions=0;
let view = new EditorView(document.querySelector("#mount"),{
  state:EditorState.create({schema,doc:initialDoc("")}),
  attributes:{id:"prompt-textarea","aria-label":"Offline structured composer"},
  dispatchTransaction(tr) {
    transactions++;
    if(tr.docChanged)changes++;
    view.updateState(view.state.apply(tr));
  },
  handleKeyDown(_view,event) {
    if(event.key==="Enter" && !event.shiftKey){
      window.fixture.submits++;
      return true;
    }
    return false;
  }
});
window.pmFixture = {
  reset(text) {
    const doc=initialDoc(text);
    view.updateState(EditorState.create({schema,doc,selection:Selection.atEnd(doc)}));
    changes=transactions=0;
    view.focus();
  },
  // Read the actual editor model and serialize a separately reconstructed
  // document from its JSON. Neither witness uses IBPCore or innerText.
  snapshot() {
    const doc=view.state.doc, json=doc.toJSON();
    const reconstructed=schema.nodeFromJSON(json);
    doc.check();reconstructed.check();
    return {text:serialized(doc),roundTrip:serialized(reconstructed),
      changes,transactions,selectionAtEnd:view.state.selection.empty &&
        view.state.selection.from===Selection.atEnd(doc).from,
      blocks:doc.childCount,size:doc.content.size};
  }
};
