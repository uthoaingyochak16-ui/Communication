import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { useLocation } from "react-router-dom";

const AdminPageTitleContext = createContext(null);

export function AdminPageTitleProvider({ children }) {
  const [pageTitle, setPageTitle] = useState(null);
  const value = useMemo(() => ({ pageTitle, setPageTitle }), [pageTitle]);

  return <AdminPageTitleContext.Provider value={value}>{children}</AdminPageTitleContext.Provider>;
}

export function useAdminPageTitleContext() {
  return useContext(AdminPageTitleContext);
}

export function useAdminPageTitle(title) {
  const { setPageTitle } = useAdminPageTitleContext();
  const location = useLocation();

  useEffect(() => {
    if (!title) return undefined;
    const activeTitle = { pathname: location.pathname, title };
    setPageTitle(activeTitle);
    return () => {
      setPageTitle((current) => current === activeTitle ? null : current);
    };
  }, [location.pathname, setPageTitle, title]);
}
