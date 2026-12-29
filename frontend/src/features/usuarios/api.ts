import { api } from '@/api/client'
import type { User } from '@/features/auth/api'

export type Rol = User['rol']

export interface Usuario extends User {
  activo: boolean
}

export const usuariosApi = {
  list: () => api.get<Usuario[]>('/usuarios'),
  crear: (payload: { nombre: string; email: string; rol: Rol; password: string }) =>
    api.post<Usuario>('/usuarios', payload),
  cambiar: (id: string, cambios: { rol?: Rol; activo?: boolean; password?: string }) =>
    api.patch<Usuario>(`/usuarios/${id}`, cambios),
}
