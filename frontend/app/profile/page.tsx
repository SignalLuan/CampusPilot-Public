import type {Metadata} from 'next';
import {ProfilePage} from '@/components/profile';
export const metadata:Metadata={title:'编辑我的方向'};
export default function Page(){return <ProfilePage/>;}
