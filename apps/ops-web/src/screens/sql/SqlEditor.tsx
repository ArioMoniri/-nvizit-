"use client";
/**
 * The SQL editor of the explorer: CodeMirror 6 with the PostgreSQL dialect, highlighting, bracket
 * matching, history and autocomplete of keywords, the masked views and their columns.
 *
 * Bundled with the panel (no CDN, no worker, no network). The editor lives in a shadow root: there
 * CodeMirror hands its styles to the browser as constructable style sheets, which the gateway's hash-only
 * `style-src` allows (in the page itself it would add a <style> element, which that policy blocks). The
 * page's colour variables reach into the shadow root, so the light and dark themes apply. Tab is left to
 * the browser, so the keyboard can always leave the editor; Ctrl+Enter (⌘+Enter) runs the query.
 */
import { autocompletion, closeBrackets, closeBracketsKeymap, completionKeymap } from "@codemirror/autocomplete";
import { defaultKeymap, history, historyKeymap } from "@codemirror/commands";
import { PostgreSQL, sql } from "@codemirror/lang-sql";
import { bracketMatching, HighlightStyle, indentOnInput, syntaxHighlighting } from "@codemirror/language";
import { Compartment, EditorState } from "@codemirror/state";
import { drawSelection, EditorView, highlightActiveLine, keymap, lineNumbers, placeholder } from "@codemirror/view";
import { tags } from "@lezer/highlight";
import { forwardRef, useEffect, useImperativeHandle, useRef } from "react";

export type SqlEditorHandle = {
  setDoc: (text: string) => void;
  getDoc: () => string;
  focus: () => void;
};

type Props = {
  initial: string;
  /** `{ view: [columns] }`, from the API's schema. */
  schema: Record<string, string[]>;
  label: string;
  /** Read out with the label (kept inside the shadow root, where an id of the page cannot be referred to). */
  hint?: string;
  placeholderText: string;
  onChange: (text: string) => void;
  onRun: () => void;
};

/** Token colours from the page's variables (light and dark), each at least 4.5:1 on the editor's ground. */
const highlight = HighlightStyle.define([
  { tag: [tags.keyword, tags.operatorKeyword, tags.modifier], color: "var(--sqlx-kw)", fontWeight: "600" },
  { tag: [tags.string, tags.special(tags.string)], color: "var(--sqlx-str)" },
  { tag: [tags.number, tags.bool, tags.null], color: "var(--sqlx-num)" },
  { tag: [tags.lineComment, tags.blockComment], color: "var(--sqlx-comment)", fontStyle: "italic" },
  { tag: [tags.typeName, tags.standard(tags.name)], color: "var(--sqlx-type)" },
  { tag: [tags.function(tags.variableName), tags.special(tags.name)], color: "var(--sqlx-fn)" },
  { tag: [tags.operator, tags.punctuation, tags.bracket], color: "var(--sqlx-text)" },
  { tag: [tags.name, tags.variableName, tags.propertyName], color: "var(--sqlx-text)" },
]);

const frame = EditorView.theme({
  "&": { backgroundColor: "var(--sqlx-editor-bg)", color: "var(--sqlx-text)", fontSize: "14px", minHeight: "180px" },
  "&.cm-focused": { outline: "2px solid var(--ops-focus)", outlineOffset: "2px" },
  ".cm-scroller": { fontFamily: "var(--ops-mono)", lineHeight: "1.55", maxHeight: "40vh" },
  ".cm-content": { caretColor: "var(--sqlx-text)", padding: "10px 0" },
  ".cm-gutters": { backgroundColor: "var(--sqlx-gutter-bg)", color: "var(--sqlx-muted)", border: "none" },
  ".cm-activeLine": { backgroundColor: "var(--sqlx-active-line)" },
  ".cm-activeLineGutter": { backgroundColor: "var(--sqlx-active-line)" },
  ".cm-selectionBackground, &.cm-focused .cm-selectionBackground, ::selection": { backgroundColor: "var(--sqlx-selection)" },
  ".cm-cursor": { borderLeftColor: "var(--sqlx-text)" },
  ".cm-placeholder": { color: "var(--sqlx-muted)" },
  ".cm-matchingBracket": { backgroundColor: "var(--sqlx-selection)", outline: "1px solid var(--sqlx-muted)" },
  ".cm-tooltip": { backgroundColor: "var(--sqlx-panel-bg)", color: "var(--sqlx-text)", border: "1px solid var(--sqlx-border)" },
  ".cm-tooltip-autocomplete > ul > li[aria-selected]": { backgroundColor: "var(--sqlx-accent-bg)", color: "var(--sqlx-text)" },
  ".cm-completionDetail": { color: "var(--sqlx-muted)" },
});

export const SqlEditor = forwardRef<SqlEditorHandle, Props>(function SqlEditor(
  { initial, schema, label, hint, placeholderText, onChange, onRun },
  ref,
) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  const language = useRef(new Compartment());
  const handlers = useRef({ onChange, onRun });
  handlers.current = { onChange, onRun };

  useEffect(() => {
    if (!host.current) return;
    const shadow = host.current.shadowRoot ?? host.current.attachShadow({ mode: "open" });
    shadow.replaceChildren();
    const attrs: Record<string, string> = { "aria-label": label, "aria-multiline": "true" };
    if (hint) {
      const note = document.createElement("span");
      note.id = "sqlx-editor-hint";
      note.textContent = hint;
      note.hidden = true;
      shadow.append(note);
      attrs["aria-describedby"] = note.id;
    }
    const parent = document.createElement("div");
    shadow.append(parent);
    const editor = new EditorView({
      root: shadow,
      parent,
      state: EditorState.create({
        doc: initial,
        extensions: [
          lineNumbers(),
          history(),
          drawSelection(),
          indentOnInput(),
          bracketMatching(),
          closeBrackets(),
          highlightActiveLine(),
          autocompletion({ activateOnTyping: true, icons: false }),
          language.current.of(sql({ dialect: PostgreSQL, schema, upperCaseKeywords: true })),
          syntaxHighlighting(highlight),
          frame,
          placeholder(placeholderText),
          EditorView.contentAttributes.of(attrs),
          EditorView.lineWrapping,
          keymap.of([
            { key: "Mod-Enter", preventDefault: true, run: () => (handlers.current.onRun(), true) },
            ...closeBracketsKeymap,
            ...completionKeymap,
            ...historyKeymap,
            ...defaultKeymap,
          ]),
          EditorView.updateListener.of((u) => {
            if (u.docChanged) handlers.current.onChange(u.state.doc.toString());
          }),
        ],
      }),
    });
    view.current = editor;
    return () => {
      editor.destroy();
      view.current = null;
    };
    // The editor is made once; the schema and the text are pushed in below and through the handle.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    view.current?.dispatch({ effects: language.current.reconfigure(sql({ dialect: PostgreSQL, schema, upperCaseKeywords: true })) });
  }, [schema]);

  useImperativeHandle(ref, () => ({
    setDoc: (text: string) => {
      const v = view.current;
      if (!v) return;
      v.dispatch({ changes: { from: 0, to: v.state.doc.length, insert: text }, selection: { anchor: text.length } });
    },
    getDoc: () => view.current?.state.doc.toString() ?? "",
    focus: () => view.current?.focus(),
  }));

  return <div ref={host} className="sqlx-editor" />;
});
