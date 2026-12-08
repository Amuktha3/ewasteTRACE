import { createContext, useContext } from 'react';

export const AuthCtx = createContext(null);
export const useAuth = () => useContext(AuthCtx);
export const isStaff = (u) => !!u && (u.role === 'ADMIN' || u.role === 'AUDITOR');
export const go = (path) => { window.location.hash = path; };
