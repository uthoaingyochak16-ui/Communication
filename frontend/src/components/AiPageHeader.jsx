/** The top row of an AI এজেন্ট page: no title (the menu already names the page), only the page's own status /
 *  buttons, right-aligned on one line. Nothing is drawn when a page has none. */
export default function AiPageHeader({ actions, className = "" }) {
  if (!actions) return null;
  return (
    <div className={`mb-3 flex flex-shrink-0 flex-wrap items-center justify-end gap-2 ${className}`}>
      {actions}
    </div>
  );
}
