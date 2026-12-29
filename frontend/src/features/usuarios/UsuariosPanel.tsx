import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { errorMessage } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { SelectNative } from '@/components/ui/select-native'
import { useAuth } from '@/features/auth/AuthProvider'
import { usuariosApi, type Rol, type Usuario } from './api'

const KEY = ['usuarios']
const PASSWORD_MIN = 12
const VACIO = { nombre: '', email: '', rol: 'editor' as Rol, password: '' }
const ROLES: { value: Rol; label: string }[] = [
  { value: 'editor', label: 'Editor' },
  { value: 'admin', label: 'Administrador' },
]

function FilaUsuario({ usuario, esPropio }: { usuario: Usuario; esPropio: boolean }) {
  const qc = useQueryClient()
  const [restableciendo, setRestableciendo] = useState(false)
  const [password, setPassword] = useState('')
  const cambiar = useMutation({
    mutationFn: (cambios: Parameters<typeof usuariosApi.cambiar>[1]) => usuariosApi.cambiar(usuario.id, cambios),
    onSuccess: () => {
      setRestableciendo(false)
      setPassword('')
      qc.invalidateQueries({ queryKey: KEY })
      toast.success('Usuario actualizado.')
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  return (
    <li className="flex flex-col gap-2 rounded-lg border border-border p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <div className="min-w-0 flex-1">
          <p className="truncate font-medium">
            {usuario.nombre}
            {esPropio && <span className="text-muted-foreground"> (tú)</span>}
            {!usuario.activo && <span className="text-danger"> · sin acceso</span>}
          </p>
          <p className="truncate text-xs text-muted-foreground">{usuario.email}</p>
        </div>
        {esPropio ? (
          <span className="text-xs text-muted-foreground">Administrador</span>
        ) : (
          <>
            <SelectNative
              aria-label={`Rol de ${usuario.nombre}`}
              className="!h-8 w-36 text-xs"
              value={usuario.rol}
              disabled={cambiar.isPending}
              onChange={(e) => cambiar.mutate({ rol: e.target.value as Rol })}
            >
              {ROLES.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </SelectNative>
            <Button size="sm" variant="secondary" onClick={() => setRestableciendo((v) => !v)}>
              Nueva contraseña
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={cambiar.isPending}
              onClick={() => cambiar.mutate({ activo: !usuario.activo })}
            >
              {usuario.activo ? 'Quitar acceso' : 'Devolver acceso'}
            </Button>
          </>
        )}
      </div>
      {restableciendo && (
        <form
          className="flex flex-wrap gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            cambiar.mutate({ password })
          }}
        >
          <Input
            type="password"
            autoComplete="new-password"
            className="min-w-56 flex-1"
            placeholder={`Contraseña temporal (mín. ${PASSWORD_MIN} caracteres)`}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <Button type="submit" size="sm" disabled={password.length < PASSWORD_MIN || cambiar.isPending}>
            Guardar
          </Button>
        </form>
      )}
    </li>
  )
}

export function UsuariosPanel() {
  const qc = useQueryClient()
  const { user } = useAuth()
  const lista = useQuery({ queryKey: KEY, queryFn: usuariosApi.list })
  const [form, setForm] = useState(VACIO)
  const crear = useMutation({
    mutationFn: () => usuariosApi.crear(form),
    onSuccess: (u) => {
      setForm(VACIO)
      qc.invalidateQueries({ queryKey: KEY })
      toast.success(`Usuario creado: ${u.nombre}.`)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const puedeCrear =
    form.nombre.trim() !== '' && form.email.includes('@') && form.password.length >= PASSWORD_MIN && !crear.isPending

  return (
    <div className="flex max-w-2xl flex-col gap-6">
      <form
        className="flex max-w-md flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          if (puedeCrear) crear.mutate()
        }}
      >
        <h2 className="text-sm font-semibold">Nuevo usuario</h2>
        <Input placeholder="Nombre" autoComplete="off" value={form.nombre} onChange={(e) => setForm({ ...form, nombre: e.target.value })} />
        <Input type="email" placeholder="Correo" autoComplete="off" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
        <SelectNative aria-label="Rol" value={form.rol} onChange={(e) => setForm({ ...form, rol: e.target.value as Rol })}>
          {ROLES.map((r) => (
            <option key={r.value} value={r.value}>
              {r.label}
            </option>
          ))}
        </SelectNative>
        <Input
          type="password"
          autoComplete="new-password"
          placeholder={`Contraseña temporal (mín. ${PASSWORD_MIN} caracteres)`}
          value={form.password}
          onChange={(e) => setForm({ ...form, password: e.target.value })}
        />
        <Button type="submit" disabled={!puedeCrear} className="self-start">
          {crear.isPending ? 'Creando…' : 'Crear usuario'}
        </Button>
      </form>

      <div className="flex flex-col gap-2">
        <h2 className="text-sm font-semibold">Usuarios</h2>
        {lista.isLoading ? (
          <p className="text-sm text-muted-foreground">Cargando…</p>
        ) : lista.isError ? (
          <p className="text-sm text-danger">{errorMessage(lista.error)}</p>
        ) : (
          <ul className="flex flex-col gap-2">
            {lista.data?.map((u) => <FilaUsuario key={u.id} usuario={u} esPropio={u.id === user?.id} />)}
          </ul>
        )}
      </div>
    </div>
  )
}
