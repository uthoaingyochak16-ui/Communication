const STEPS = ["প্রোগ্রাম", "তথ্য দিন", "সফল"];

export default function RegistrationProgress({ step, completed = false }) {
  const currentStep = completed ? STEPS.length : Math.min(Math.max(step, 1), STEPS.length);

  return (
    <aside aria-label="রেজিস্ট্রেশন অগ্রগতি" className="fixed right-2 top-1/2 z-40 -translate-y-1/2 sm:right-4">
      <ol className="flex flex-col items-center gap-2.5" aria-label="রেজিস্ট্রেশনের ধাপ">
        {STEPS.map((label, index) => {
          const isCurrent = index + 1 === currentStep;
          const isComplete = completed || index + 1 < currentStep;
          return (
            <li
              key={label}
              aria-label={`${label}${isCurrent ? ", বর্তমান ধাপ" : isComplete ? ", সম্পন্ন" : ", বাকি"}`}
              className="flex items-center justify-center"
            >
              <span
                aria-current={isCurrent ? "step" : undefined}
                className={`block rounded-full transition-all duration-300 ${
                  isCurrent
                    ? "h-8 w-1.5 bg-slate-900"
                    : isComplete
                      ? "h-2 w-2 bg-blue-700"
                      : "h-2 w-2 bg-slate-500"
                }`}
              />
            </li>
          );
        })}
      </ol>
    </aside>
  );
}
