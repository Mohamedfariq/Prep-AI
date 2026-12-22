import type React from 'react';

export type CodeLanguage = 'python' | 'javascript' | 'java' | 'cpp' | 'c';

export const CODE_LANGUAGE_OPTIONS: Array<{ value: CodeLanguage; label: string }> = [
  { value: 'python', label: 'Python 3' },
  { value: 'javascript', label: 'JavaScript (Node.js)' },
  { value: 'java', label: 'Java (OpenJDK)' },
  { value: 'cpp', label: 'C++ (GCC 17)' },
  { value: 'c', label: 'C (GCC)' },
];

export function handleCodeEditorKeyDown(
  e: React.KeyboardEvent<HTMLTextAreaElement>,
  code: string,
  setCode: (nextCode: string) => void,
  onCursorUpdate?: (el: HTMLTextAreaElement) => void,
): void {
  const textarea = e.currentTarget;
  const { selectionStart, selectionEnd } = textarea;
  const value = code;
  const tabString = '    ';

  if (e.key === 'Tab') {
    e.preventDefault();

    if (e.shiftKey) {
      const lineStartIndex =
        selectionStart === 0 ? 0 : value.lastIndexOf('\n', selectionStart - 1) + 1;
      const selectedBlock = value.substring(lineStartIndex, selectionEnd);
      const lines = selectedBlock.split('\n');

      let dedentedCharsFirstLine = 0;
      let totalDedented = 0;

      const dedentedLines = lines.map((line, idx) => {
        const match = line.match(/^ {1,4}/);
        if (match) {
          const spacesToRemove = match[0].length;
          totalDedented += spacesToRemove;
          if (idx === 0) dedentedCharsFirstLine = spacesToRemove;
          return line.slice(spacesToRemove);
        }
        return line;
      });

      const newText =
        value.substring(0, lineStartIndex) +
        dedentedLines.join('\n') +
        value.substring(selectionEnd);

      setCode(newText);

      requestAnimationFrame(() => {
        const newStart = Math.max(lineStartIndex, selectionStart - dedentedCharsFirstLine);
        const newEnd = Math.max(newStart, selectionEnd - totalDedented);
        textarea.setSelectionRange(newStart, newEnd);
        onCursorUpdate?.(textarea);
      });
    } else if (selectionStart === selectionEnd) {
      const newText =
        value.substring(0, selectionStart) + tabString + value.substring(selectionEnd);
      setCode(newText);

      requestAnimationFrame(() => {
        textarea.setSelectionRange(selectionStart + 4, selectionStart + 4);
        onCursorUpdate?.(textarea);
      });
    } else {
      const lineStartIndex =
        selectionStart === 0 ? 0 : value.lastIndexOf('\n', selectionStart - 1) + 1;
      const selectedBlock = value.substring(lineStartIndex, selectionEnd);
      const lines = selectedBlock.split('\n');
      const indentedLines = lines.map((line) => tabString + line);
      const newText =
        value.substring(0, lineStartIndex) +
        indentedLines.join('\n') +
        value.substring(selectionEnd);
      const addedTotal = tabString.length * lines.length;

      setCode(newText);

      requestAnimationFrame(() => {
        textarea.setSelectionRange(selectionStart + 4, selectionEnd + addedTotal);
        onCursorUpdate?.(textarea);
      });
    }
    return;
  }

  if (e.key === 'Enter') {
    const lineStartIndex =
      selectionStart === 0 ? 0 : value.lastIndexOf('\n', selectionStart - 1) + 1;
    const currentLine = value.substring(lineStartIndex, selectionStart);
    const match = currentLine.match(/^(\s*)/);
    const indent = match ? match[1] : '';
    const trimmedRight = currentLine.trimEnd();
    const opensBlock = trimmedRight.endsWith(':') || trimmedRight.endsWith('{');
    const extraIndent = opensBlock ? tabString : '';
    const nextChar = value.charAt(selectionEnd);

    if (indent || opensBlock) {
      e.preventDefault();
      if (trimmedRight.endsWith('{') && nextChar === '}') {
        const insertion = `\n${indent}${tabString}\n${indent}`;
        const newText =
          value.substring(0, selectionStart) + insertion + value.substring(selectionEnd);
        const caretPos = selectionStart + 1 + indent.length + tabString.length;
        setCode(newText);
        requestAnimationFrame(() => {
          textarea.setSelectionRange(caretPos, caretPos);
          onCursorUpdate?.(textarea);
        });
      } else {
        const insertion = `\n${indent}${extraIndent}`;
        const newText =
          value.substring(0, selectionStart) + insertion + value.substring(selectionEnd);
        const caretPos = selectionStart + insertion.length;
        setCode(newText);
        requestAnimationFrame(() => {
          textarea.setSelectionRange(caretPos, caretPos);
          onCursorUpdate?.(textarea);
        });
      }
    }
  }
}
