import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2, Plus } from 'lucide-react'
import { toast } from 'sonner'

import { errorMessage } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { radarApi } from './api'

const MIN_CARACTERES = 200

/** Para una noticia que llegó por correo o por otra vía: no es pauta ni viene de una fuente del Radar. */
export function AgregarNoticiaPanel({ onAgregada }: { onAgregada: () => void }) {
  const queryClient = useQueryClient()
  const [titulo, setTitulo] = useState('')
  const [texto, setTexto] = useState('')
  const [fuente, setFuente] = useState('')

  const agregarMutation = useMutation({
    mutationFn: () => radarApi.agregarManual(titulo, texto, fuente),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['radar-candidatos'] })
      toast.success('Noticia agregada al Radar. Ya puedes pulsar «Crear noticia».')
      setTitulo('')
      setTexto('')
      setFuente('')
      onAgregada()
    },
    onError: (err) => toast.error(errorMessage(err)),
  })

  const caracteres = texto.trim().length
  const puedeAgregar = titulo.trim().length > 0 && caracteres >= MIN_CARACTERES && !agregarMutation.isPending

  return (
    <div className="space-y-2 rounded-lg border border-border bg-card p-3">
      <p className="text-sm font-medium">Agregar una noticia que te llegó</p>
      <p className="text-xs text-muted-foreground">
        Pega el comunicado o la nota. Entra al Radar lista para «Crear noticia»: la IA la redacta con tus
        reglas y queda como borrador en WordPress (nunca se publica sola). No lleva pauta ni cobro.
      </p>
      <Input
        placeholder="Título de la noticia"
        value={titulo}
        maxLength={300}
        onChange={(e) => setTitulo(e.target.value)}
      />
      <Textarea
        rows={10}
        placeholder="Pega aquí el texto completo…"
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
      />
      <Input
        placeholder="¿Quién lo envía? (opcional; por ejemplo: Fundación Cocha Molina). Si lo dejas vacío: Comunicado de prensa"
        value={fuente}
        maxLength={36}
        onChange={(e) => setFuente(e.target.value)}
      />
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" disabled={!puedeAgregar} onClick={() => agregarMutation.mutate()}>
          {agregarMutation.isPending ? <Loader2 className="animate-spin" /> : <Plus />}
          Agregar al Radar
        </Button>
        <span className="text-xs text-muted-foreground">
          {caracteres} caracteres{caracteres < MIN_CARACTERES ? ` (mínimo ${MIN_CARACTERES})` : ''}
        </span>
      </div>
    </div>
  )
}
