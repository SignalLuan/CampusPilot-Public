import {ActionsPage} from '@/components/actions';
export const dynamic='force-dynamic';
export default async function Page({searchParams}:{searchParams:Promise<{project?:string}>}){const query=await searchParams;return <ActionsPage initialProject={typeof query.project==='string'&&/^[a-f0-9]{32}$/.test(query.project)?query.project:undefined}/>;}
