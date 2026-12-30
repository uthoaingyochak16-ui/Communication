import AppIcon from "./AppIcon.jsx";

export default function AgentChatButton({ inverted = false }) {
  return (
    <button
      type="button"
      onClick={() => window.dispatchEvent(new Event("qf:open-ai-widget"))}
      className={`flex h-8 w-8 items-center justify-center rounded-full transition focus:outline-none focus:ring-2 focus:ring-[#84ADFF] ${
        inverted
          ? "bg-white/15 text-white ring-1 ring-white/25 hover:bg-white/25"
          : "border border-[#E4E7EC] bg-white text-[#2554C7] shadow-sm hover:border-[#B2CCFF] hover:bg-[#EEF4FF]"
      }`}
      aria-label="AI সহকারী খুলুন"
      title="Quantum AI"
    >
      <AppIcon name="ai-agent" size={20} className={inverted ? "text-white" : "text-[#2554C7]"} />
    </button>
  );
}
