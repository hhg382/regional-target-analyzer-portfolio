import { Clipboard, Eye, EyeOff, X } from "lucide-react";
import type { InputHTMLAttributes } from "react";
import { Button } from "./Button";

interface TextFieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "onChange"> {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  helpText?: string;
  error?: string;
  secret?: boolean;
  revealed?: boolean;
  configured?: boolean;
  dirty?: boolean;
  onToggleReveal?: () => void;
  onPasteFromClipboard?: () => void;
  onDisconnect?: () => void;
}

export function TextField({
  id,
  label,
  value,
  onChange,
  helpText,
  error,
  secret,
  revealed,
  configured,
  dirty,
  onToggleReveal,
  onPasteFromClipboard,
  onDisconnect,
  ...inputProps
}: TextFieldProps) {
  const helpId = `${id}-help`;
  const errorId = `${id}-error`;
  const description = [helpText ? helpId : "", error ? errorId : ""].filter(Boolean).join(" ") || undefined;

  return (
    <div className="field">
      <div className="field-label-row">
        <label htmlFor={id}>{label}</label>
        <span className="field-state">
          {dirty ? "변경사항이 있어요" : configured ? "등록됨" : "미등록"}
        </span>
      </div>
      <div className="field-control">
        <input
          id={id}
          value={value}
          type={secret && !revealed ? "password" : "text"}
          aria-describedby={description}
          onChange={(event) => onChange(event.target.value.replace(/[\r\n]+/g, "").trimStart())}
          {...inputProps}
        />
        {secret && onToggleReveal && (
          <Button
            size="icon"
            variant="ghost"
            aria-label={revealed ? `${label} 숨기기` : `${label} 보기`}
            icon={revealed ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
            onClick={onToggleReveal}
          />
        )}
        {onPasteFromClipboard && (
          <Button
            size="icon"
            variant="ghost"
            aria-label={`${label} 붙여넣기`}
            icon={<Clipboard aria-hidden="true" />}
            onClick={onPasteFromClipboard}
          />
        )}
        {configured && onDisconnect && (
          <Button
            size="icon"
            variant="ghost"
            aria-label={`${label} 연결 해제`}
            icon={<X aria-hidden="true" />}
            onClick={onDisconnect}
          />
        )}
      </div>
      {helpText && <p id={helpId} className="field-help">{helpText}</p>}
      {error && <p id={errorId} className="field-error">{error}</p>}
    </div>
  );
}
