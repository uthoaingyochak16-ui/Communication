import { useEffect, useRef, useState } from "react";
import { contactError } from "../utils/contactValidation.js";

/**
 * A phone (kind="phone": a mobile number), helpline (kind="helpline": mobile,
 * landline or short hotline) or e-mail (kind="email") <input> that checks the value
 * as soon as the user leaves the field: red border + hint when wrong, green
 * border + "✓ সঠিক" when right. While a hint is showing it updates on every
 * keystroke, so it disappears the moment the value is fixed.
 *
 * The browser also refuses to submit the surrounding <form> while the value is
 * wrong (setCustomValidity), with the same hint. Every other prop goes to the
 * <input> unchanged; the server checks again on save.
 *
 * `original`: the value already saved. Left unchanged it is never flagged, so an
 * older number in another format does not block editing the rest of a record
 * (the server skips unchanged values the same way).
 */
export default function ContactInput({ kind, value, original, onChange, onBlur, className = "", ref: externalRef, ...props }) {
  const inputRef = useRef(null);
  const [checked, setChecked] = useState(false);
  const unchanged = original !== undefined && String(value ?? "").trim() === String(original ?? "").trim();
  const error = unchanged ? "" : contactError(kind, value);
  const filled = Boolean(String(value ?? "").trim());

  useEffect(() => {
    inputRef.current?.setCustomValidity(error);
  }, [error]);

  const setRefs = (node) => {
    inputRef.current = node;
    if (typeof externalRef === "function") externalRef(node);
    else if (externalRef) externalRef.current = node;
  };

  const showError = checked && Boolean(error);
  const showValid = checked && filled && !error && !unchanged;

  return (
    <>
      <input
        {...props}
        ref={setRefs}
        // not type="email": the browser's own e-mail check would add a second,
        // different rule (and block an unchanged `original`); inputMode still
        // brings up the e-mail keyboard on phones
        type={kind === "email" ? "text" : "tel"}
        inputMode={kind === "email" ? "email" : "tel"}
        autoComplete={props.autoComplete ?? (kind === "email" ? "email" : kind === "phone" ? "tel" : "off")}
        value={value ?? ""}
        onChange={onChange}
        onBlur={(event) => {
          setChecked(true);
          onBlur?.(event);
        }}
        onInvalid={() => setChecked(true)}
        aria-invalid={showError || undefined}
        className={`${className} ${showError ? "!border-rose-500" : showValid ? "!border-emerald-500" : ""}`}
      />
      {showError && <span role="alert" className="mt-1 block text-[11px] font-medium text-rose-600">{error}</span>}
      {showValid && <span className="mt-1 block text-[11px] font-medium text-emerald-600">✓ সঠিক</span>}
    </>
  );
}
