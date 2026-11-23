#!/usr/bin/env python3
"""Construye la colección Postman versionada a partir de los contratos locales."""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs/postman/Alejandria.postman_collection.json"
folders: dict[str, list[dict]] = {}


def add(folder, name, method, path, status, *, auth=None, body=None, save=None,
        checks="", requires=(), mutation=False, internal=False, setup="", root=False):
    prefix = ("{{recommendation_url}}" if root else "{{recommendation_url}}/api/v1") if internal else "{{base_url}}"
    url = prefix + path
    headers = []
    if auth:
        headers.append({"key": "Authorization", "value": "Bearer {{" + auth + "}}", "type": "text"})
        requires = (*requires, auth)
    request = {"method": method, "header": headers, "url": url}
    if body is not None:
        headers.append({"key": "Content-Type", "value": "application/json", "type": "text"})
        request["body"] = {"mode": "raw", "raw": body, "options": {"raw": {"language": "json"}}}
    conditions = []
    if mutation:
        conditions.append("pm.variables.get('allow_mutations') !== 'true'")
    if internal:
        conditions.append("pm.variables.get('run_internal') !== 'true'")
    conditions.extend(f"!pm.variables.get('{key}')" for key in requires)
    before = []
    if conditions:
        before.append("if (" + " || ".join(conditions) + ") { console.warn('Omitida: revise las variables y habilitación de la colección.'); pm.execution.skipRequest(); }")
    if setup:
        before.append(setup)
    after = [f"pm.test('HTTP {status}', () => pm.response.to.have.status({status}));"]
    if status not in (200, 201) or path.startswith('/health') or (root and path in ('/docs', '/redoc')):
        pass
    else:
        after.append("pm.test('Respuesta JSON válida', () => pm.expect(pm.response.json()).to.be.an('object'));")
    if save:
        for variable, expression in save.items():
            after.append(f"if (pm.response.code === {status}) {{ const value = {expression}; pm.test('{variable} presente', () => pm.expect(value).to.not.be.oneOf([undefined, null, ''])); if (value !== undefined && value !== null) pm.collectionVariables.set('{variable}', String(value)); }}")
    if checks:
        after.append(checks)
    events = []
    if before:
        events.append({"listen": "prerequest", "script": {"type": "text/javascript", "exec": before}})
    events.append({"listen": "test", "script": {"type": "text/javascript", "exec": after}})
    folders.setdefault(folder, []).append({"name": name, "event": events, "request": request})


def go(folder, name, method, path, status=200, **kwargs):
    add(folder, name, method, "/api/v1" + path, status, **kwargs)


def body(**values):
    return json.dumps(values, ensure_ascii=False)


def key(name):
    return {name: "pm.response.json().id"}


def main():
    add('01 Salud y seguridad', 'Salud proceso', 'GET', '/health', 200,
        checks="pm.test('Cuerpo ok', () => pm.expect(pm.response.text()).to.equal('ok'));")
    add('01 Salud y seguridad', 'Salud PostgreSQL', 'GET', '/health/ready', 200,
        checks="pm.test('Base disponible', () => pm.expect(pm.response.text()).to.equal('ready'));")
    go('01 Salud y seguridad', 'Sin credenciales se rechaza', 'GET', '/auth/me', 401)
    go('01 Salud y seguridad', 'Inicio de sesión inválido', 'POST', '/auth/login', 401,
       body=body(email='no-existe-postman@example.org', password='clave-invalida-segura'))

    f = '02 Identidad y permisos'
    setup = "['reader_id','reader2_id','reader_token','reader2_token','admin_token','work_id','author_id','genre_id','work_temp_id','author_temp_id','genre_temp_id','book_id','book_temp_id','copy_id','request_id','request_cancel_id','request_reject_id','loan_id','renewal_id','renewal_cancel_id','reservation_b_id','reservation_cancel_id','loan_b_id'].forEach(k => pm.collectionVariables.unset(k)); const id = Date.now().toString() + Math.floor(Math.random()*100000); pm.collectionVariables.set('run_id', id); pm.collectionVariables.set('reader_email', 'postman-' + id + '@example.org'); pm.collectionVariables.set('reader2_email', 'postman-b-' + id + '@example.org'); pm.collectionVariables.set('reader_password', 'Postman-Test-' + id + '-abc!');"
    reg = '{"email":"{{reader_email}}","display_name":"Lector Postman","password":"{{reader_password}}"}'
    go(f, 'Registrar lector A', 'POST', '/auth/register', 201, body=reg, mutation=True, setup=setup, save=key('reader_id'))
    go(f, 'Rechazar correo duplicado', 'POST', '/auth/register', 409, body=reg, mutation=True, requires=('reader_id',))
    go(f, 'Registrar lector B', 'POST', '/auth/register', 201, mutation=True, requires=('reader_email',),
       body='{"email":"{{reader2_email}}","display_name":"Lector B Postman","password":"{{reader_password}}"}', save=key('reader2_id'))
    for label, email, token in [('A', 'reader_email', 'reader_token'), ('B', 'reader2_email', 'reader2_token'), ('administrador', 'admin_email', 'admin_token')]:
        pwd = 'admin_password' if label == 'administrador' else 'reader_password'
        go(f, f'Login {label}', 'POST', '/auth/login', 200, requires=(email, pwd),
           body='{"email":"{{' + email + '}}","password":"{{' + pwd + '}}"}',
           save={token: 'pm.response.json().access_token'})
    go(f, 'Mi identidad', 'GET', '/auth/me', auth='reader_token',
       checks="pm.test('No expone hash', () => pm.expect(pm.response.json()).not.to.have.property('password_hash'));")
    go(f, 'Lector no administra usuarios', 'GET', '/users', 403, auth='reader_token')
    go(f, 'Listar usuarios', 'GET', '/users?limit=5', auth='admin_token', checks="pm.test('Lista paginada', () => pm.expect(pm.response.json().data).to.be.an('array'));")
    go(f, 'Actualizar roles de lector de prueba', 'PUT', '/users/{{reader_id}}/roles', auth='admin_token', mutation=True, requires=('reader_id',), body=body(roles=['lector']))
    go(f, 'Desactivar lector B', 'PATCH', '/users/{{reader2_id}}/active', auth='admin_token', mutation=True, requires=('reader2_id',), body=body(is_active=False))
    go(f, 'Cuenta desactivada rechazada', 'GET', '/auth/me', 401, auth='reader2_token')
    go(f, 'Reactivar lector B', 'PATCH', '/users/{{reader2_id}}/active', auth='admin_token', mutation=True, requires=('reader2_id',), body=body(is_active=True))

    f = '03 Catálogo y ejemplares'
    for kind, noun, payload in [('works', 'obra', '{"title":"Obra Postman {{run_id}}"}'), ('authors', 'autor', '{"name":"Autor Postman {{run_id}}"}'), ('genres', 'género', '{"name":"Genero Postman {{run_id}}"}')]:
        singular = {'works':'work', 'authors':'author', 'genres':'genre'}[kind]
        go(f, f'Crear {noun}', 'POST', '/'+kind, auth='admin_token', mutation=True, requires=('run_id',), body=payload, save=key(singular+'_id'))
        go(f, f'Listar {noun}', 'GET', '/'+kind+'?limit=5', auth='reader_token', checks="pm.test('Lista paginada', () => pm.expect(pm.response.json().data).to.be.an('array'));")
        go(f, f'Consultar {noun}', 'GET', '/'+kind+'/{{'+singular+'_id}}', auth='reader_token', requires=(singular+'_id',))
        go(f, f'Actualizar {noun}', 'PUT', '/'+kind+'/{{'+singular+'_id}}', auth='admin_token', mutation=True, requires=(singular+'_id',), body=payload)
        go(f, f'Crear {noun} temporal para borrar', 'POST', '/'+kind, auth='admin_token', mutation=True, requires=('run_id',), body=payload.replace('Postman ', 'Postman temporal '), save=key(singular+'_temp_id'))
        go(f, f'Eliminar {noun} temporal', 'DELETE', '/'+kind+'/{{'+singular+'_temp_id}}', auth='admin_token', mutation=True, requires=(singular+'_temp_id',), checks="pm.test('Eliminado', () => pm.expect(pm.response.json().deleted).to.eql(true));")
    book = '{"title":"Libro Postman {{run_id}}","work_id":{{work_id}},"authors":[{"author_id":{{author_id}},"role":"author"}],"genre_ids":[{{genre_id}}]}'
    go(f, 'Crear libro', 'POST', '/books', 201, auth='admin_token', mutation=True, requires=('work_id','author_id','genre_id'), body=book, save=key('book_id'))
    go(f, 'Listar libros', 'GET', '/books?limit=5', auth='reader_token', checks="pm.test('Lista paginada', () => pm.expect(pm.response.json().data).to.be.an('array'));")
    go(f, 'Consultar libro', 'GET', '/books/{{book_id}}', auth='reader_token', requires=('book_id',))
    go(f, 'Actualizar libro', 'PUT', '/books/{{book_id}}', auth='admin_token', mutation=True, requires=('book_id','work_id','author_id','genre_id'), body=book)
    go(f, 'Crear libro temporal', 'POST', '/books', 201, auth='admin_token', mutation=True, requires=('run_id',), body='{"title":"Libro temporal {{run_id}}"}', save=key('book_temp_id'))
    go(f, 'Eliminar libro temporal', 'DELETE', '/books/{{book_temp_id}}', auth='admin_token', mutation=True, requires=('book_temp_id',))
    copy = '{"inventory_code":"POSTMAN-{{run_id}}","status":"circulating","location":"Prueba"}'
    go(f, 'Crear ejemplar', 'POST', '/books/{{book_id}}/copies', auth='admin_token', mutation=True, requires=('book_id','run_id'), body=copy, save=key('copy_id'))
    go(f, 'Actualizar ejemplar', 'PUT', '/books/{{book_id}}/copies/{{copy_id}}', auth='admin_token', mutation=True, requires=('book_id','copy_id','run_id'), body=copy)
    go(f, 'Consultar ejemplares', 'GET', '/books/{{book_id}}/copies', auth='reader_token', requires=('book_id',), checks="pm.test('Un ejemplar disponible', () => { const b=pm.response.json(); pm.expect(b.total).to.eql(1); pm.expect(b.available).to.eql(1); });")
    go(f, 'Libro sin ID externo no tiene similares', 'GET', '/books/{{book_id}}/similar', 409, auth='reader_token', requires=('book_id',))

    f = '04 Personalización'
    p = '/users/me/preferences/genres'
    go(f, 'Preferencias iniciales', 'GET', p, auth='reader_token')
    go(f, 'Guardar preferencias', 'PUT', p, auth='reader_token', mutation=True, requires=('genre_id',), body='{"genre_ids":[{{genre_id}}]}')
    go(f, 'Eliminar una preferencia', 'DELETE', p+'/{{genre_id}}', auth='reader_token', mutation=True, requires=('genre_id',))
    go(f, 'Restaurar preferencia', 'PUT', p, auth='reader_token', mutation=True, requires=('genre_id',), body='{"genre_ids":[{{genre_id}}]}')
    go(f, 'Vaciar preferencias', 'DELETE', p, auth='reader_token', mutation=True)
    go(f, 'Guardar preferencia nuevamente', 'PUT', p, auth='reader_token', mutation=True, requires=('genre_id',), body='{"genre_ids":[{{genre_id}}]}')
    go(f, 'Rating inválido cero', 'PUT', '/users/me/ratings/{{book_id}}', 400, auth='reader_token', mutation=True, requires=('book_id',), body=body(rating=0))
    go(f, 'Crear rating', 'PUT', '/users/me/ratings/{{book_id}}', auth='reader_token', mutation=True, requires=('book_id',), body=body(rating=5))
    go(f, 'Listar ratings', 'GET', '/users/me/ratings', auth='reader_token', checks="pm.test('Lista de ratings', () => pm.expect(pm.response.json().data).to.be.an('array'));")
    go(f, 'Eliminar rating', 'DELETE', '/users/me/ratings/{{book_id}}', auth='reader_token', mutation=True, requires=('book_id',))
    go(f, 'Historial sin perfil histórico', 'GET', '/users/me/ratings/historical', 409, auth='reader_token')
    go('08 Pruebas con datos existentes - opcional', 'Historial con perfil histórico', 'GET', '/users/me/ratings/historical?limit=5', auth='historical_reader_token', checks="pm.test('Origen de historial',()=>pm.expect(pm.response.json().source).to.eql('goodreads_train'));")
    go(f, 'Registrar interacción', 'POST', '/users/me/interactions', 201, auth='reader_token', mutation=True, requires=('book_id',), body='{"book_id":{{book_id}},"interaction_type":"view"}')
    go(f, 'Listar interacciones', 'GET', '/users/me/interactions', auth='reader_token', checks="pm.test('Lista de interacciones', () => pm.expect(pm.response.json().data).to.be.an('array'));")

    f = '05 Circulación - ejecutar en orden'
    for path, label in [('loan-requests','solicitudes'),('loans','préstamos'),('renewals','renovaciones'),('reservations','reservas')]:
        go(f, 'Listar '+label, 'GET', '/'+path, auth='reader_token', checks="pm.test('Lista paginada', () => pm.expect(pm.response.json().data).to.be.an('array'));")
    req = '{"book_id":{{book_id}}}'
    go(f, 'Crear solicitud para cancelar', 'POST', '/loan-requests', 201, auth='reader_token', mutation=True, requires=('book_id',), body=req, save=key('request_cancel_id'))
    go(f, 'Cancelar solicitud', 'POST', '/loan-requests/{{request_cancel_id}}/cancel', auth='reader_token', mutation=True, requires=('request_cancel_id',))
    go(f, 'Crear solicitud para rechazar', 'POST', '/loan-requests', 201, auth='reader_token', mutation=True, requires=('book_id',), body=req, save=key('request_reject_id'))
    go(f, 'Rechazar solicitud', 'POST', '/loan-requests/{{request_reject_id}}/reject', auth='admin_token', mutation=True, requires=('request_reject_id',), body=body(reason='Prueba de rechazo'))
    go(f, 'Crear solicitud para entregar', 'POST', '/loan-requests', 201, auth='reader_token', mutation=True, requires=('book_id',), body=req, save=key('request_id'))
    go(f, 'Rechazar solicitud pendiente duplicada', 'POST', '/loan-requests', 409, auth='reader_token', mutation=True, requires=('book_id','request_id'), body=req)
    go(f, 'Entregar préstamo', 'POST', '/loan-requests/{{request_id}}/deliver', auth='admin_token', mutation=True, requires=('request_id','copy_id'), body='{"copy_id":{{copy_id}}}', save=key('loan_id'))
    go(f, 'Solicitar renovación para cancelar', 'POST', '/loans/{{loan_id}}/renewals', auth='reader_token', mutation=True, requires=('loan_id',), save=key('renewal_cancel_id'))
    go(f, 'Cancelar renovación', 'POST', '/renewals/{{renewal_cancel_id}}/cancel', auth='reader_token', mutation=True, requires=('renewal_cancel_id',))
    go(f, 'Solicitar renovación para aprobar', 'POST', '/loans/{{loan_id}}/renewals', auth='reader_token', mutation=True, requires=('loan_id',), save=key('renewal_id'))
    go(f, 'Aprobar renovación', 'POST', '/renewals/{{renewal_id}}/decision', auth='admin_token', mutation=True, requires=('renewal_id',), body=body(approve=True))
    go(f, 'Lector B reserva ejemplar ocupado', 'POST', '/reservations', 201, auth='reader2_token', mutation=True, requires=('book_id','loan_id'), body=req, save=key('reservation_b_id'), checks="if(pm.response.code===201) pm.test('Reserva en espera',()=>pm.expect(pm.response.json().status).to.eql('waiting'));")
    go(f, 'Devolver préstamo de A', 'POST', '/loans/{{loan_id}}/return', auth='admin_token', mutation=True, requires=('loan_id','reservation_b_id'))
    go(f, 'Recoger reserva de B', 'POST', '/reservations/{{reservation_b_id}}/pickup', auth='admin_token', mutation=True, requires=('reservation_b_id',), save=key('loan_b_id'))
    go(f, 'Devolver préstamo de B', 'POST', '/loans/{{loan_b_id}}/return', auth='admin_token', mutation=True, requires=('loan_b_id',))
    go(f, 'Reservar para cancelar', 'POST', '/reservations', 201, auth='reader_token', mutation=True, requires=('book_id','loan_b_id'), body=req, save=key('reservation_cancel_id'))
    go(f, 'Cancelar reserva propia', 'POST', '/reservations/{{reservation_cancel_id}}/cancel', auth='reader_token', mutation=True, requires=('reservation_cancel_id',))

    f = '06 Recomendaciones Go'
    go(f, 'Consultar recomendaciones', 'GET', '/users/me/recommendations?limit=5', auth='reader_token', checks="pm.test('Contrato de recomendaciones',()=>{const b=pm.response.json();pm.expect(b.status).to.be.a('string');pm.expect(b.recommendations).to.be.an('array');});")
    go(f, 'Límite inválido', 'GET', '/users/me/recommendations?limit=51', 400, auth='reader_token')
    go(f, 'Generar nueva tanda', 'POST', '/users/me/recommendations/refresh?limit=5', auth='reader_token', mutation=True, body=body(current_book_ids=[]), checks="pm.test('Contrato de recomendaciones',()=>pm.expect(pm.response.json().recommendations).to.be.an('array'));")
    go('08 Pruebas con datos existentes - opcional', 'Similares con correspondencia', 'GET', '/books/{{indexed_local_book_id}}/similar?limit=5', auth='reader_token', requires=('indexed_local_book_id',), checks="pm.test('Lista de similares',()=>pm.expect(pm.response.json().recommendations).to.be.an('array'));")

    f = '07 FastAPI interno - opcional'
    for path, label in [('/health/live','Liveness'),('/health/ready','Readiness')]:
        add(f, label, 'GET', path, 200, internal=True, checks="pm.test('Estado de salud',()=>pm.expect(pm.response.json().ready).to.be.a('boolean'));")
    for path, label in [('/docs','Swagger UI'),('/redoc','ReDoc'),('/openapi.json','Esquema OpenAPI')]:
        add(f, label, 'GET', path, 200, internal=True, root=True)
    add(f, 'Recomendar por preferencias', 'POST', '/recommendations/preferences', 200, internal=True, body=body(preferences={'genres':['poetry'],'authors':[],'keywords':[]},limit=5), checks="pm.test('Recomendaciones',()=>pm.expect(pm.response.json().recommendations).to.be.an('array'));")
    add(f, 'Preferencias inválidas', 'POST', '/recommendations/preferences', 422, internal=True, body=body(preferences={'genres':[],'authors':[],'keywords':[]},limit=5))
    add(f, 'Libros similares', 'GET', '/recommendations/similar/{{goodreads_book_id}}?limit=5', 200, internal=True, requires=('goodreads_book_id',))
    for route, title in [('hybrid','Híbrido histórico'),('content-only','Contenido histórico'),('collaborative','Colaborativo histórico')]:
        add(f, title, 'GET', '/recommendations/'+route+'/{{goodreads_user_id}}?limit=5', 200, internal=True, requires=('goodreads_user_id',))
    add(f, 'Híbrido histórico POST', 'POST', '/recommendations/hybrid', 200, internal=True, requires=('goodreads_user_id',), body='{"goodreads_user_id":"{{goodreads_user_id}}","limit":5,"exclude_book_ids":[]}')
    add(f, 'Historial histórico', 'POST', '/recommendations/history', 200, internal=True, requires=('goodreads_user_id',), body='{"goodreads_user_id":"{{goodreads_user_id}}","limit":5,"offset":0}')
    add(f, 'Modelo fold-in', 'GET', '/recommendations/local/model', 200, internal=True, checks="pm.test('Firma disponible',()=>pm.expect(pm.response.json().model_signature).to.be.a('string'));")
    zero = '0'*64
    add(f, 'Ajuste rechaza firma incompatible', 'POST', '/recommendations/local/fit', 409, internal=True, body=body(expected_signature=zero,ratings=[]))
    add(f, 'Híbrido local rechaza firma incompatible', 'POST', '/recommendations/local/hybrid', 409, internal=True, body=body(profile={'model_signature':zero,'input_hash':zero,'vector':[0.0],'bias':0.0,'positive_book_ids':['1']},limit=5,exclude_book_ids=[]))
    collection = {
        'info': {'name': 'AlejandrIA — API y pruebas', 'description': 'Pruebas de Go y FastAPI. Las escrituras se omiten salvo allow_mutations=true. Usar únicamente base desechable. Ver docs/postman/README.md.', 'schema': 'https://schema.getpostman.com/json/collection/v2.1.0/collection.json'},
        'variable': [{'key':k,'value':v,'type':'string'} for k,v in {
            'base_url':'http://127.0.0.1:8080', 'recommendation_url':'http://127.0.0.1:8000',
            'allow_mutations':'false','run_internal':'false','admin_email':'','admin_password':'',
            'goodreads_book_id':'','goodreads_user_id':'','historical_reader_token':'','indexed_local_book_id':''}.items()],
        'item': [{'name':name,'item':items} for name,items in sorted(folders.items())],
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(collection, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(f'{OUTPUT.relative_to(ROOT)}: {sum(map(len, folders.values()))} solicitudes')


if __name__ == '__main__':
    main()
