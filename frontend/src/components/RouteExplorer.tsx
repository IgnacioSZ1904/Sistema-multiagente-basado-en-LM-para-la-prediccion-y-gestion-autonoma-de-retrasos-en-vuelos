import { useEffect, useMemo, useState } from 'react'
import { getRoutes, type RoutesResponse } from '../api/client'
import { Search } from 'lucide-react'
import { errorMessage } from '../lib/errors'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

export function RouteExplorer() {
  const [data, setData] = useState<RoutesResponse | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [filterText, setFilterText] = useState('')
  const [selectedOrigin, setSelectedOrigin] = useState<string | null>(null)

  useEffect(() => {
    getRoutes()
      .then((payload) => {
        setData(payload)
        setSelectedOrigin(payload.origins[0] ?? null)
      })
      .catch((requestError: unknown) => setError(errorMessage(requestError)))
      .finally(() => setLoading(false))
  }, [])

  const origins = useMemo(() => data?.origins ?? [], [data])
  const filteredOrigins = useMemo(() => {
    const needle = filterText.trim().toLowerCase()
    if (!needle) return origins
    return origins.filter((origin) => origin.toLowerCase().includes(needle))
  }, [origins, filterText])

  const destinations = selectedOrigin ? (data?.routes[selectedOrigin] ?? []) : []

  return (
    <Card className="gap-3 lg:min-h-0 lg:flex-[0.7_1_0]">
      <CardHeader>
        <CardTitle>Rutas disponibles</CardTitle>
        <CardDescription>Aeropuertos de origen y destinos según los datos históricos de vuelos.</CardDescription>
      </CardHeader>

      <CardContent className="flex min-h-0 flex-1 flex-col gap-3">
        {error ? <p className="text-destructive text-sm">{error}</p> : null}
        {loading ? <p className="text-muted-foreground text-sm">Cargando...</p> : null}

        {!loading && !error ? (
          <>
            <div className="relative">
              <Search className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2" />
              <Input
                type="text"
                className="pl-9"
                placeholder="Buscar ciudad de origen..."
                aria-label="Buscar ciudad de origen"
                value={filterText}
                onChange={(event) => setFilterText(event.target.value)}
              />
            </div>

            <div className="grid min-h-0 flex-1 grid-cols-2 gap-3">
              <ul className="flex max-h-72 flex-col gap-1 overflow-y-auto lg:max-h-none">
                {filteredOrigins.map((origin) => (
                  <li key={origin}>
                    <button
                      type="button"
                      className={cn(
                        'w-full cursor-pointer rounded-md px-2.5 py-1.5 text-left text-sm transition-colors',
                        origin === selectedOrigin ? 'bg-primary text-primary-foreground' : 'hover:bg-accent',
                      )}
                      aria-pressed={origin === selectedOrigin}
                      onClick={() => setSelectedOrigin(origin)}
                    >
                      {origin}
                    </button>
                  </li>
                ))}
                {filteredOrigins.length === 0 ? (
                  <li className="text-muted-foreground px-2.5 text-sm">Sin resultados.</li>
                ) : null}
              </ul>

              {selectedOrigin ? (
                <div className="flex max-h-72 min-h-0 flex-col gap-2 overflow-y-auto lg:max-h-none">
                  <h3 className="text-sm font-semibold">Destinos desde {selectedOrigin}</h3>
                  <ul className="text-muted-foreground space-y-1 text-sm">
                    {destinations.map((destination) => (
                      <li key={destination}>{destination}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          </>
        ) : null}
      </CardContent>
    </Card>
  )
}
