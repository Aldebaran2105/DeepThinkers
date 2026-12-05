import base64
import binascii
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache
from time import monotonic
from uuid import uuid4

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from infra.operations.allocation import allocate


IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}')
ALLOCATION_ID = re.compile(r'[0-9a-f]{32}')
SOURCES = {'simulation': 'deepthinkers.ticketing.simulation', 'external': 'deepthinkers.ticketing.external'}
DETAIL_TYPE = 'OccupancyObserved'
LOGGER = logging.getLogger(__name__)


class ApiError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


@lru_cache(maxsize=3)
def aws(service):
    return boto3.client(service)


@lru_cache(maxsize=2)
def ticket_mode(time_window):
    secret = aws('secretsmanager').get_secret_value(SecretId=os.environ['TICKETING_CONFIG_ARN'])
    try:
        mode = json.loads(secret['SecretString'])['mode']
        if mode not in SOURCES:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise RuntimeError('Invalid ticketing configuration') from None
    return mode


def tenant_table(tenant_id):
    credentials = aws('sts').assume_role(
        RoleArn=os.environ['TENANT_ROLE_ARN'], RoleSessionName='operations-tenant',
        DurationSeconds=900, Tags=[{'Key': 'TenantId', 'Value': tenant_id}],
    )['Credentials']
    return boto3.resource(
        'dynamodb', aws_access_key_id=credentials['AccessKeyId'],
        aws_secret_access_key=credentials['SecretAccessKey'], aws_session_token=credentials['SessionToken'],
    ).Table(os.environ['OPERATIONS_TABLE'])


def iso(timestamp):
    return timestamp.astimezone(timezone.utc).isoformat(timespec='microseconds').replace('+00:00', 'Z')


def key(tenant_id, sort_key):
    return {'PK': f'TENANT#{tenant_id}', 'SK': sort_key}


def json_response(status, body):
    return {
        'statusCode': status,
        'headers': {'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store'},
        'body': json.dumps(body, ensure_ascii=False),
    }


def read_json(event):
    try:
        raw = event.get('body') or ''
        if event.get('isBase64Encoded'):
            raw = base64.b64decode(raw, validate=True)
        if len(raw) > 262144:
            raise ApiError(413, 'Solicitud demasiado grande.')
        result = json.loads(raw)
    except ApiError:
        raise
    except (ValueError, binascii.Error):
        raise ApiError(400, 'Se requiere un objeto JSON válido.') from None
    if not isinstance(result, dict):
        raise ApiError(400, 'Se requiere un objeto JSON válido.')
    return result


def identifier(value):
    return isinstance(value, str) and bool(IDENTIFIER.fullmatch(value))


def allowed_fields(body, fields):
    if set(body) - fields:
        raise ApiError(400, 'La solicitud contiene campos desconocidos.')


def whole_number(data, field, minimum, maximum):
    value = data.get(field)
    if type(value) is not int or not minimum <= value <= maximum:
        raise ApiError(400, f'{field} debe ser un entero entre {minimum} y {maximum}.')
    return value


def branch_view(item):
    capacity = int(item['capacity'])
    occupancy = int(item['occupancy']) if 'occupancy' in item else None
    on_duty, desired = int(item['staff_on_duty']), int(item['desired_staff'])
    return {
        'branch_id': item['SK'].split('#', 1)[1], 'name': item['name'],
        'capacity': capacity, 'occupancy': occupancy,
        'full': None if occupancy is None else occupancy >= capacity,
        'staff_on_duty': on_duty, 'desired_staff': desired, 'staff_needed': max(desired - on_duty, 0),
        'version': int(item['version']), 'ticket_source': item.get('ticket_source'),
        'ticket_observed_at': item.get('ticket_observed_at'), 'ticket_event_id': item.get('ticket_event_id'),
    }


def list_branches(table, tenant_id):
    query = {
        'KeyConditionExpression': 'PK = :tenant AND begins_with(SK, :prefix)',
        'ExpressionAttributeValues': {':tenant': f'TENANT#{tenant_id}', ':prefix': 'BRANCH#'},
        'ConsistentRead': True,
    }
    result = []
    while True:
        page = table.query(**query)
        result.extend(branch_view(item) for item in page['Items'])
        if 'LastEvaluatedKey' not in page:
            return result
        query['ExclusiveStartKey'] = page['LastEvaluatedKey']


def put_branch(table, tenant_id, branch_id, body):
    if not identifier(branch_id):
        raise ApiError(400, 'Identificador de sede inválido.')
    allowed_fields(body, {'name', 'capacity', 'staff_on_duty', 'desired_staff', 'version'})
    name = body.get('name')
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100 or not name.isprintable():
        raise ApiError(400, 'El nombre debe tener de 1 a 100 caracteres imprimibles.')
    values = {
        ':name': name.strip(), ':capacity': whole_number(body, 'capacity', 1, 100000),
        ':on_duty': whole_number(body, 'staff_on_duty', 0, 10000),
        ':desired': whole_number(body, 'desired_staff', 0, 10000), ':one': 1,
    }
    conditions = {}
    if 'version' in body:
        version = whole_number(body, 'version', 0, 2147483647)
        if version == 0:
            conditions['ConditionExpression'] = 'attribute_not_exists(PK)'
        else:
            conditions['ConditionExpression'] = '#version = :expected'
            values[':expected'] = version
    try:
        updated = table.update_item(
            Key=key(tenant_id, f'BRANCH#{branch_id}'),
            UpdateExpression='SET #name = :name, #capacity = :capacity, staff_on_duty = :on_duty, '
                             'desired_staff = :desired ADD #version :one',
            ExpressionAttributeNames={'#name': 'name', '#capacity': 'capacity', '#version': 'version'},
            ExpressionAttributeValues=values, ReturnValues='ALL_NEW', **conditions,
        )
    except ClientError as error:
        if error.response['Error']['Code'] != 'ConditionalCheckFailedException':
            raise
        raise ApiError(409, 'La sede cambió. Actualiza la página e intenta de nuevo.') from None
    return branch_view(updated['Attributes'])


def simulate_ticket(table, tenant_id, body):
    allowed_fields(body, {'branch_id', 'occupancy'})
    if ticket_mode(int(monotonic() // 60)) != 'simulation':
        raise ApiError(409, 'La fuente de turnos configurada es externa.')
    branch_id = body.get('branch_id')
    if not identifier(branch_id):
        raise ApiError(400, 'Identificador de sede inválido.')
    occupancy = whole_number(body, 'occupancy', 0, 100000)
    record = table.get_item(Key=key(tenant_id, f'BRANCH#{branch_id}'), ConsistentRead=True)
    if 'Item' not in record:
        raise ApiError(404, 'Sede no encontrada.')

    event_id = uuid4().hex
    observation = {
        'tenant_id': tenant_id, 'branch_id': branch_id, 'occupancy': occupancy,
        'observed_at': iso(datetime.now(timezone.utc)), 'event_id': event_id,
    }
    result = aws('events').put_events(Entries=[{
        'EventBusName': os.environ['TICKETING_BUS'], 'Source': SOURCES['simulation'],
        'DetailType': DETAIL_TYPE, 'Detail': json.dumps(observation),
    }])
    if result['FailedEntryCount']:
        raise ApiError(503, 'La observación de turnos no pudo enviarse. Intenta de nuevo.')
    return {'event_id': event_id, 'status': 'accepted'}


def read_workers(body, known_branches):
    allowed_fields(body, {'workers'})
    workers = body.get('workers')
    if not isinstance(workers, list) or not 1 <= len(workers) <= 50:
        raise ApiError(400, 'Envía de 1 a 50 trabajadores disponibles.')
    seen = set()
    for worker in workers:
        if not isinstance(worker, dict):
            raise ApiError(400, 'Cada trabajador debe ser un objeto.')
        allowed_fields(worker, {'worker_id', 'branch_costs'})
        worker_id, costs = worker.get('worker_id'), worker.get('branch_costs')
        if not identifier(worker_id) or worker_id in seen:
            raise ApiError(400, 'Los identificadores de trabajadores deben ser válidos y únicos.')
        if not isinstance(costs, dict) or len(costs) > 50 or set(costs) - known_branches:
            raise ApiError(400, 'Los costos deben corresponder a un máximo de 50 sedes registradas.')
        if any(type(cost) is not int or not 0 <= cost <= 1000000 for cost in costs.values()):
            raise ApiError(400, 'Cada costo debe ser un entero entre 0 y 1000000.')
        seen.add(worker_id)
    return workers


def create_allocation(table, tenant_id, body):
    branches = list_branches(table, tenant_id)
    workers = read_workers(body, {branch['branch_id'] for branch in branches})
    demand = {branch['branch_id']: branch['staff_needed'] for branch in branches if branch['staff_needed']}
    if len(demand) > 50:
        raise ApiError(409, 'Una asignación admite hasta 50 sedes con necesidades de personal.')

    allocation_id = uuid4().hex
    result = allocate(workers, demand)
    result.update(allocation_id=allocation_id, created_at=iso(datetime.now(timezone.utc)))
    table.put_item(
        Item={**key(tenant_id, f'ALLOCATION#{allocation_id}'), **result},
        ConditionExpression='attribute_not_exists(PK)',
    )
    return result


def get_allocation(table, tenant_id, allocation_id):
    if not ALLOCATION_ID.fullmatch(allocation_id or ''):
        raise ApiError(404, 'Asignación no encontrada.')
    record = table.get_item(Key=key(tenant_id, f'ALLOCATION#{allocation_id}'), ConsistentRead=True).get('Item')
    if record is None:
        raise ApiError(404, 'Asignación no encontrada.')
    return {
        'allocation_id': record['allocation_id'], 'created_at': record['created_at'],
        'assignments': [{**entry, 'cost': int(entry['cost'])} for entry in record['assignments']],
        'unassigned_workers': record['unassigned_workers'],
        'unfilled_slots': [{**entry, 'count': int(entry['count'])} for entry in record['unfilled_slots']],
        'total_cost': int(record['total_cost']),
    }


def get_portfolio(table, tenant_id):
    record = table.get_item(Key=key(tenant_id, 'PORTFOLIO#LATEST'), ConsistentRead=True).get('Item')
    if record is None:
        return None
    size, count = record.get('cohort_size'), record.get('expected_count')
    if not isinstance(size, Decimal) or size < 1 or size != size.to_integral_value():
        raise RuntimeError('Invalid portfolio configuration')
    if not isinstance(count, Decimal) or not 0 <= count <= size:
        raise RuntimeError('Invalid portfolio configuration')
    as_of, model_version = record.get('as_of'), record.get('model_version')
    if not isinstance(as_of, str) or not isinstance(model_version, str):
        raise RuntimeError('Invalid portfolio configuration')
    return {'cohort_size': int(size), 'expected_count': float(count), 'as_of': as_of, 'model_version': model_version}


def api(event, context):
    claims = event.get('requestContext', {}).get('authorizer', {}).get('jwt', {}).get('claims', {})
    tenant_id = claims.get('custom:tenant_id')
    if claims.get('token_use') != 'id' or not identifier(tenant_id):
        return json_response(403, {'error': 'Identidad de la organización inválida.'})
    route = event.get('routeKey')
    params = event.get('pathParameters') or {}
    try:
        table = tenant_table(tenant_id)
        if route == 'GET /branches':
            return json_response(200, {
                'branches': list_branches(table, tenant_id), 'ticketing_mode': ticket_mode(int(monotonic() // 60)),
            })
        if route == 'PUT /branches/{branch_id}':
            return json_response(200, {'branch': put_branch(table, tenant_id, params.get('branch_id'), read_json(event))})
        if route == 'POST /ticketing/simulate':
            return json_response(202, simulate_ticket(table, tenant_id, read_json(event)))
        if route == 'POST /allocations':
            return json_response(201, create_allocation(table, tenant_id, read_json(event)))
        if route == 'GET /allocations/{allocation_id}':
            return json_response(200, get_allocation(table, tenant_id, params.get('allocation_id')))
        if route == 'GET /portfolio':
            return json_response(200, {'portfolio': get_portfolio(table, tenant_id)})
        return json_response(404, {'error': 'Ruta no encontrada.'})
    except ApiError as error:
        return json_response(error.status, {'error': str(error)})
    except (BotoCoreError, ClientError, RuntimeError):
        LOGGER.error('Operational dependency failed')
        return json_response(503, {'error': 'Servicio temporalmente no disponible.'})


def apply_ticket(event, context):
    mode = ticket_mode(int(monotonic() // 60))
    if event.get('source') != SOURCES[mode] or event.get('detail-type') != DETAIL_TYPE:
        return {'status': 'ignored_source'}
    detail = event.get('detail')
    if not isinstance(detail, dict):
        raise RuntimeError('Invalid ticket observation')
    tenant_id, branch_id, event_id = (detail.get(field) for field in ('tenant_id', 'branch_id', 'event_id'))
    if not all(identifier(value) for value in (tenant_id, branch_id, event_id)):
        raise RuntimeError('Invalid ticket observation')
    try:
        timestamp = datetime.fromisoformat(detail['observed_at'])
        occupancy = whole_number(detail, 'occupancy', 0, 100000)
        if timestamp.utcoffset() is None or timestamp > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError
    except (KeyError, TypeError, ValueError, OverflowError):
        raise RuntimeError('Invalid ticket observation') from None
    observed_at = iso(timestamp)
    order = f'{observed_at}#{event_id}'
    table = tenant_table(tenant_id)
    branch_key = key(tenant_id, f'BRANCH#{branch_id}')
    try:
        table.update_item(
            Key=branch_key,
            UpdateExpression='SET occupancy = :occupancy, ticket_source = :mode, ticket_observed_at = :observed, '
                             'ticket_event_id = :event_id, ticket_order = :order',
            ConditionExpression='attribute_exists(PK) AND (attribute_not_exists(ticket_order) OR ticket_order < :order)',
            ExpressionAttributeValues={
                ':occupancy': occupancy, ':mode': 'simulated' if mode == 'simulation' else mode,
                ':observed': observed_at, ':event_id': event_id, ':order': order,
            },
        )
    except ClientError as error:
        if error.response['Error']['Code'] != 'ConditionalCheckFailedException':
            raise RuntimeError('Ticket observation storage failed') from None
        if 'Item' not in table.get_item(Key=branch_key, ConsistentRead=True):
            raise RuntimeError('Ticket branch not registered') from None
        return {'status': 'ignored_duplicate_or_old'}
    return {'status': 'recorded'}
