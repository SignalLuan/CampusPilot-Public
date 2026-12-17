'use client';
import type {ReactNode} from 'react';
import {sessionIdentity} from '@/lib/auth-client';
import {AuthProvider,useAuth} from './auth';
import {PersonalProvider} from './personal-match';
import {FavoritesProvider} from './favorites-provider';
import {AppShell} from './app-shell';
import {AssistantSelectionProvider} from './assistant-selection';
function PrivateScope({children}:{children:ReactNode}){
  const {session}=useAuth();
  return <PersonalProvider key={sessionIdentity(session)}><FavoritesProvider><AssistantSelectionProvider><AppShell>{children}</AppShell></AssistantSelectionProvider></FavoritesProvider></PersonalProvider>;
}
export function AccountProviders({children}:{children:ReactNode}){return <AuthProvider><PrivateScope>{children}</PrivateScope></AuthProvider>;}
