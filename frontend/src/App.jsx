import { Suspense, useEffect } from "react";
import { Routes, Route, Navigate, useSearchParams } from "react-router-dom";
import lazyPage from "./utils/lazyPage.js";

// Public pages and the admin panel are separate downloads: a guest opening the
// registration link gets only the registration code.
const Landing = lazyPage(() => import("./pages/Landing.jsx"));
const Registration = lazyPage(() => import("./pages/Registration.jsx"));
const RegistrationSuccess = lazyPage(() => import("./pages/RegistrationSuccess.jsx"));
const VerifyRegistration = lazyPage(() => import("./pages/VerifyRegistration.jsx"));
const RegistrationError = lazyPage(() => import("./pages/RegistrationError.jsx"));
const AdminApp = lazyPage(() => import("./pages/admin/AdminApp.jsx"));
const Signup = lazyPage(() => import("./pages/Signup.jsx"));
const ForgotPassword = lazyPage(() => import("./pages/admin/ForgotPassword.jsx"));
const ResetPassword = lazyPage(() => import("./pages/admin/ResetPassword.jsx"));
const ProgramFeedback = lazyPage(() => import("./pages/ProgramFeedback.jsx"));
import useHorizontalDragScroll from "./hooks/useHorizontalDragScroll.js";
import { readProjectRef } from "./hooks/useProjectRef.js";
import ShortLink from "./pages/ShortLink.jsx";

export default function App() {
  useHorizontalDragScroll();

  return (
    <Suspense fallback={<Loading />}>
    <Routes>
      <Route path="/" element={<RootRoute />} />
      <Route path="/s/:code" element={<ShortLink />} />
      <Route path="/register" element={<Registration />} />
      <Route path="/register/success" element={<RegistrationSuccess />} />
      <Route path="/register/error" element={<RegistrationError />} />
      <Route path="/verify/:regId" element={<VerifyRegistration />} />
      <Route path="/feedback/:token" element={<ProgramFeedback />} />
      <Route path="/admin/*" element={<AdminApp />} />
      <Route path="/signup" element={<Signup />} />
      <Route path="/forgot-password" element={<ForgotPassword />} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route path="*" element={onPublicDomain() ? <NotFound /> : <Navigate to="/admin" replace />} />
    </Routes>
    </Suspense>
  );
}

function Loading() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-bg" aria-busy="true">
      <div className="h-8 w-8 animate-spin rounded-full border-2 border-[#C7D7FE] border-t-[#2554C7]" />
    </div>
  );
}

function RootRoute() {
  const [searchParams] = useSearchParams();
  const projectRef = readProjectRef(searchParams);

  // Published event links use an opaque, keyless query token.
  // The bare base URL is now the software login entry point.
  useEffect(() => {
    // the guest will press "রেজিস্ট্রেশন করুন" next: fetch that page now
    if (projectRef) Registration.preload().catch(() => {});
  }, [projectRef]);
  if (projectRef) return <Landing />;
  // the program-link domain has no control panel (the server answers 404 there): never send visitors to it
  return onPublicDomain() ? <NotFound /> : <Navigate to="/admin" replace />;
}

function onPublicDomain() {
  const base = document.querySelector('meta[name="qf-public-base"]')?.getAttribute("content");
  return Boolean(base) && base === window.location.origin;
}

function NotFound() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-[#F9FAFB] px-4 text-center">
      <div>
        <p className="text-5xl font-black text-[#D0D5DD]">404</p>
        <p className="mt-2 text-sm text-[#667085]">এই পাতাটি পাওয়া যায়নি। প্রোগ্রামের রেজিস্ট্রেশন লিংকটি আবার দেখে নিন।</p>
      </div>
    </div>
  );
}
