import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { addSuperAdmin, handoverSuperAdmin, listDirectory, listSuperAdmins, removeSuperAdmin } from "../../api/guest.js";
import { ShieldIcon } from "../../components/Icons.jsx";
import UserPicker from "../../components/UserPicker.jsx";
import PasswordInput from "../../components/PasswordInput.jsx";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import { Badge, Btn, Card, ErrorLine, INPUT, PageHeader, Person, errorText } from "./ui.jsx";

// The signed-in user object is re-read by AdminApp on window focus / realtime changes.
const refreshMe = () => window.dispatchEvent(new Event("focus"));
const MAX_SUPER_ADMINS = 4; // backend permissions.MAX_SUPER_ADMINS

export default function SuperAdminsPage() {
  const navigate = useNavigate();
  const [admins, setAdmins] = useState([]);
  const [people, setPeople] = useState([]);
  const [addId, setAddId] = useState("");
  const [handId, setHandId] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [a, d] = await Promise.all([listSuperAdmins(), listDirectory({ limit: 100 })]);
      setAdmins(a.data);
      setPeople(d.data);
    } catch (err) {
      setError(errorText(err));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);
  useRealtimeRefresh(["users"], load);

  const candidates = people.filter((p) => !p.is_super_admin);
  const full = admins.length >= MAX_SUPER_ADMINS; // never more than 4 (the server refuses too)
  const me = admins.find((a) => a.is_me);

  async function run(action, done) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
      done?.();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const add = () =>
    run(async () => {
      await addSuperAdmin(addId);
      setAddId("");
      setNotice("নতুন সুপার এডমিন যোগ হয়েছে।");
      await load();
    });

  const remove = (admin) => {
    const self = admin.is_me;
    if (!confirm(self ? "আপনি নিজের সুপার এডমিন রোল ছেড়ে দিচ্ছেন। নিশ্চিত?" : `${admin.name}-এর সুপার এডমিন রোল সরাবেন?`)) return;
    run(async () => {
      await removeSuperAdmin(admin.id);
      await load();
      if (self) {
        refreshMe();
        navigate("/admin", { replace: true });
      }
    });
  };

  const handover = () => {
    const target = people.find((p) => p.id === handId);
    if (!target) return setError("কার কাছে হস্তান্তর করবেন তা নির্বাচন করুন।");
    if (!password) return setError("নিশ্চিত করতে আপনার পাসওয়ার্ড দিন।");
    if (!confirm(`${target.name}-এর কাছে সুপার এডমিন রোল হস্তান্তর করবেন? আপনি আর সুপার এডমিন থাকবেন না।`)) return;
    run(async () => {
      await handoverSuperAdmin(handId, password);
      setPassword("");
      refreshMe();
      navigate("/admin", { replace: true });
    });
  };

  return (
    <div className="mx-auto max-w-3xl px-3 py-3">
      <PageHeader
        title="সুপার এডমিন"
        subtitle="একাধিক সুপার এডমিন রাখা যায়। চাইলে আপনার রোল অন্য কারো কাছে হস্তান্তর করে নিজে সাধারণ ইউজার হয়ে যেতে পারেন।"
      />
      <ErrorLine>{error}</ErrorLine>
      {notice && <div className="mb-3 rounded-lg bg-[#E6F7F5] px-3 py-2 text-xs font-semibold text-[#0B6E63]">{notice}</div>}

      <Card className="mb-5 divide-y divide-[#F2F4F7]">
        {admins.map((admin) => (
          <div key={admin.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
            <div className="min-w-[180px] flex-1">
              <Person name={admin.name} imageUrl={admin.profile_image_url} sub={admin.email || `@${admin.username}`} />
            </div>
            {admin.is_me && <Badge tone="teal">আপনি</Badge>}
            <Badge tone="blue"><ShieldIcon className="mr-1 h-3 w-3" />সুপার এডমিন</Badge>
            {admins.length > 1 && (
              <Btn variant="danger" disabled={busy} onClick={() => remove(admin)}>
                {admin.is_me ? "ছেড়ে দিন" : "সরান"}
              </Btn>
            )}
          </div>
        ))}
        {admins.length === 1 && me && <div className="px-4 py-2 text-[11px] text-[#667085]">শেষ সুপার এডমিনকে সরানো যায় না। আগে আরেকজন যোগ করুন।</div>}
      </Card>

      <Card className="mb-5 p-4">
        <h2 className="text-sm font-black text-[#101828]">আরেকজন সুপার এডমিন যোগ করুন <span className="ml-1 text-xs font-bold text-[#667085]">({admins.length} / {MAX_SUPER_ADMINS} জন)</span></h2>
        <p className="mb-3 mt-0.5 text-xs text-[#667085]">এতে আপনার সুপার এডমিন রোল থাকে; নতুন ব্যক্তিও সমান ক্ষমতা পান। সর্বোচ্চ {MAX_SUPER_ADMINS} জন সুপার এডমিন থাকতে পারেন।</p>
        {full && <div role="status" className="mb-3 rounded-lg bg-[#FFFAEB] px-3 py-2 text-xs font-semibold text-[#B54708]">ইতিমধ্যে {MAX_SUPER_ADMINS} জন সুপার এডমিন আছেন — নতুন কাউকে করতে আগে একজনকে সরান, অথবা রোল হস্তান্তর করুন।</div>}
        <div className="flex flex-col gap-2 sm:flex-row sm:items-start">
          <div className="min-w-0 flex-1">
            <UserPicker users={candidates} value={addId} onChange={setAddId} />
          </div>
          <Btn variant="primary" className="self-end sm:flex-shrink-0" disabled={!addId || busy || full} onClick={add}>সুপার এডমিন করুন</Btn>
        </div>
      </Card>

      <Card className="border-[#FEDF89] p-4">
        <h2 className="text-sm font-black text-[#101828]">রোল হস্তান্তর</h2>
        <p className="mb-3 mt-0.5 text-xs text-[#667085]">
          একজনকে সুপার এডমিন করে আপনি সাধারণ ইউজার হয়ে যাবেন (কোনো গ্রুপের সদস্যপদ থাকলে সেগুলো অক্ষত থাকবে)। নিশ্চিত করতে আপনার পাসওয়ার্ড লাগবে।
        </p>
        <div className="flex flex-col gap-2">
          <UserPicker users={candidates} value={handId} onChange={setHandId} placeholder="কার কাছে হস্তান্তর করবেন?" />
          <PasswordInput className={INPUT} placeholder="আপনার পাসওয়ার্ড" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
          <div className="flex justify-end">
            <Btn variant="danger" disabled={busy || !handId || !password} onClick={handover}>হস্তান্তর করুন</Btn>
          </div>
        </div>
      </Card>
    </div>
  );
}
