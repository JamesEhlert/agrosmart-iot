// AgroSmart V5 - confere os contratos (OpenAPI e AsyncAPI) contra o CODIGO real.
//
// A validacao de formato (o arquivo segue a especificacao?) fica com o Redocly (OpenAPI) e com o
// parser oficial do AsyncAPI, chamado aqui. Este script vai alem: le as constantes do codigo
// (Lambdas e firmware) e reprova se o contrato disser outra coisa. Assim a documentacao nao
// "envelhece" em silencio: mudou um limite no codigo e esqueceu o contrato, o CI fica vermelho.
//
// Uso: node verificar_contratos.mjs   (de dentro de docs/contratos, depois de npm install)
// Funciona no repositorio publico e no privado (procura os arquivos nos dois layouts).
import { readFileSync, existsSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import YAML from 'yaml';
import { Parser } from '@asyncapi/parser';

const AQUI = dirname(fileURLToPath(import.meta.url));
const RAIZ = resolve(AQUI, '..', '..');
const RAIZ_PRIVADO = resolve(AQUI, '..', '..', '..'); // public-docs/docs/contratos -> raiz do privado

function acha(...candidatos) {
  for (const c of candidatos) {
    for (const base of [RAIZ, RAIZ_PRIVADO]) {
      const p = join(base, c);
      if (existsSync(p)) return p;
    }
  }
  throw new Error('arquivo nao encontrado: ' + candidatos.join(' | '));
}
const ler = (p) => readFileSync(p, 'utf8');

const F = {
  sendCommand: acha('cloud/aws/lambdas/AgroSmart_V5_SendCommand/AgroSmart_V5_SendCommand.py',
    'backend/LambdasFuncs/AgroSmart_V5_SendCommand/AgroSmart_V5_SendCommand.py'),
  getTelemetry: acha('cloud/aws/lambdas/AgroSmart_V5_GetTelemetry/AgroSmart_V5_GetTelemetry.py',
    'backend/LambdasFuncs/AgroSmart_V5_GetTelemetry/AgroSmart_V5_GetTelemetry.py'),
  ack: acha('cloud/aws/lambdas/AgroSmart_V5_AckToFirestore/AgroSmart_V5_AckToFirestore.py',
    'backend/LambdasFuncs/AgroSmart_V5_AckToFirestore/AgroSmart_V5_AckToFirestore.py'),
  fwConfig: acha('firmware/station/include/config/app_config.h', 'firmware/include/config/app_config.h'),
  fwTopicos: acha('firmware/station/src/services/diagnostics_service.cpp', 'firmware/src/services/diagnostics_service.cpp'),
};
const SC = ler(F.sendCommand), GT = ler(F.getTelemetry), ACK = ler(F.ack);
const FWC = ler(F.fwConfig), FWT = ler(F.fwTopicos);
const openapi = YAML.parse(ler(join(AQUI, 'openapi.yaml')));
const asyncapiTxt = ler(join(AQUI, 'asyncapi.yaml'));
const asyncapi = YAML.parse(asyncapiTxt);

let falhas = 0, ok = 0;
function confere(nome, contrato, codigo) {
  const a = JSON.stringify(contrato), b = JSON.stringify(codigo);
  if (a === b) { ok++; console.log('  ok   ' + nome); }
  else { falhas++; console.log('  ERRO ' + nome + '\n       contrato: ' + a + '\n       codigo:   ' + b); }
}
function pega(texto, rx, rotulo) {
  const m = texto.match(rx);
  if (!m) throw new Error('nao achei no codigo: ' + rotulo + ' (o nome mudou? atualize este script)');
  return m;
}
const intPy = (txt, nome) => Number(pega(txt, new RegExp('^' + nome + '\\s*=\\s*(?:_env_int\\(\\s*"' + nome + '"\\s*,\\s*)?(\\d[\\d_]*)', 'm'), nome)[1].replace(/_/g, ''));
const intEnvPy = (txt, nome) => Number(pega(txt, new RegExp('^' + nome + '\\s*=\\s*(?:_env_nonneg_int|_env_int|int)\\(\\s*(?:os\\.getenv\\()?\\s*"' + nome + '"\\s*,\\s*"?(\\d+)', 'm'), nome)[1]);
const setPy = (txt, nome) => [...pega(txt, new RegExp('^' + nome + '\\s*=\\s*[\\{\\(]([^\\}\\)]*)[\\}\\)]', 'm'), nome)[1].matchAll(/"([^"]+)"/g)].map((m) => m[1]).sort();
const rxPy = (txt, nome) => pega(txt, new RegExp('^' + nome + '\\s*=\\s*re\\.compile\\(r"([^"]+)"\\)', 'm'), nome)[1];
const sch = (n) => openapi.components.schemas[n];
const asch = (n) => asyncapi.components.schemas[n];
const ordena = (a) => [...a].sort();

// ---------- 1. formato AsyncAPI (parser oficial) ----------
console.log('AsyncAPI: validacao pelo parser oficial');
const diag = await new Parser().validate(asyncapiTxt);
const erros = diag.filter((d) => d.severity === 0);
for (const d of erros) console.log('  ERRO ' + d.code + ' ' + d.message + ' @ ' + (d.path || []).join('.'));
if (erros.length) falhas += erros.length; else { ok++; console.log('  ok   asyncapi.yaml segue a especificacao 3.0'); }

// ---------- 2. REST x SendCommand ----------
console.log('REST (openapi.yaml) x SendCommand');
const acoesValvula = sch('ComandoValvula').properties.action.enum;
const acoesContrato = ordena([...acoesValvula, sch('ComandoConfig').properties.action.const, sch('ComandoOta').properties.action.const]);
confere('acoes de comando (ALLOWED_ACTIONS)', acoesContrato, setPy(SC, 'ALLOWED_ACTIONS'));
confere('acoes do convidado (DEMO_ALLOWED_ACTIONS)', ordena(acoesValvula), setPy(SC, 'DEMO_ALLOWED_ACTIONS'));
confere('duracao maxima (MAX_DURATION_SECONDS)', sch('ComandoValvula').properties.duration.maximum, intPy(SC, 'MAX_DURATION_SECONDS'));
confere('padrao do device_id (DEVICE_ID_RE)', sch('DeviceId').pattern, rxPy(SC, 'DEVICE_ID_RE'));
confere('padrao do command_id (COMMAND_ID_RE)', sch('CommandId').pattern, rxPy(SC, 'COMMAND_ID_RE'));
confere('padrao do passe (DEMO_INVITE_PASS_RE)', sch('ResgatePasse').properties.demo_pass_token.pattern, rxPy(SC, 'DEMO_INVITE_PASS_RE'));
// repo 1.5.1: tirado um .replace(/\\\./g, '\\.') que trocava um texto por ele mesmo (alerta do CodeQL);
// o padrao do YAML ja chega com \. e o resultado da conferencia nao muda.
confere('padrao da versao OTA (OTA_VERSION_RE)', sch('ComandoOta').properties.version.pattern, rxPy(SC, 'OTA_VERSION_RE').replace(/\(\[0-9\]\+\)/g, '[0-9]+'));
const cfg = sch('ComandoConfig').properties;
confere('intervalo da telemetria (MIN/MAX_TELEMETRY_INTERVAL_MS)', [cfg.telemetry_interval_ms.minimum, cfg.telemetry_interval_ms.maximum], [intPy(SC, 'MIN_TELEMETRY_INTERVAL_MS'), intPy(SC, 'MAX_TELEMETRY_INTERVAL_MS')]);
confere('faixa do ADC do solo (SOIL_ADC_MIN/MAX_VALID)', [cfg.soil_raw_dry.minimum, cfg.soil_raw_dry.maximum], [intPy(SC, 'SOIL_ADC_MIN_VALID'), intPy(SC, 'SOIL_ADC_MAX_VALID')]);
const disp = pega(SC, /^DISPLAY_MINUTES_MIN, DISPLAY_MINUTES_MAX = (\d+), (\d+)/m, 'DISPLAY_MINUTES');
confere('minutos da tela (DISPLAY_MINUTES_*)', [cfg.display_minutes.minimum, cfg.display_minutes.maximum], [Number(disp[1]), Number(disp[2])]);
const btn = pega(SC, /^BTN_IRRIG_MIN_MINUTES, BTN_IRRIG_MAX_MINUTES = (\d+), (\d+)/m, 'BTN_IRRIG');
confere('minutos do botao (BTN_IRRIG_*)', [cfg.btn_irrig_min.minimum, cfg.btn_irrig_min.maximum], [Number(btn[1]), Number(btn[2])]);
confere('modos da tela (LOCAL_DISPLAY_MODES)', ordena(cfg.display_mode.enum), setPy(SC, 'LOCAL_DISPLAY_MODES'));
const passe = sch('GerenciarPasse').properties.duration_minutes;
confere('validade do passe (MIN_DEMO_PASS_MINUTES / DEMO_MAX_PASS_MINUTES)', [passe.minimum, passe.maximum], [intPy(SC, 'MIN_DEMO_PASS_MINUTES'), intPy(SC, 'DEMO_MAX_PASS_MINUTES')]);
const idem = openapi.paths['/command'].post.parameters.find((p) => p.name === 'Idempotency-Key');
confere('tamanho do Idempotency-Key (MAX_IDEMPOTENCY_KEY_LEN)', idem.schema.maxLength, intPy(SC, 'MAX_IDEMPOTENCY_KEY_LEN'));
const prefixos = ordena([...sch('CommandId').description.matchAll(/`([a-z-]+)`/g)].map((m) => m[1]));
confere('prefixos reservados (RESERVED_CLIENT_CMD_PREFIXES)', prefixos, setPy(SC, 'RESERVED_CLIENT_CMD_PREFIXES'));

// ---------- 3. REST x GetTelemetry ----------
console.log('REST (openapi.yaml) x GetTelemetry');
const pTel = Object.fromEntries(openapi.paths['/telemetry'].get.parameters.map((p) => [p.name, p]));
confere('limite maximo com janela (MAX_RANGE_LIMIT)', pTel.limit.schema.maximum, intEnvPy(GT, 'MAX_RANGE_LIMIT'));
confere('limite sem janela no texto (MAX_LIMIT)', /ate 200|até 200/.test(openapi.paths['/telemetry'].get.description), intEnvPy(GT, 'MAX_LIMIT') === 200);
confere('pontos do downsample (MIN/MAX_DOWNSAMPLE_POINTS)', pTel.downsample.description.match(/(\d+)…(\d+)/).slice(1).map(Number), [intPy(GT, 'MIN_DOWNSAMPLE_POINTS'), intPy(GT, 'MAX_DOWNSAMPLE_POINTS')]);
confere('janela maxima de 90 dias (MAX_TIME_WINDOW_SEC)', /90 dias/.test(openapi.paths['/telemetry'].get.description), /MAX_TIME_WINDOW_SEC\s*=\s*_env_int\("MAX_TIME_WINDOW_SEC",\s*90 \* 86400,/.test(GT));
const descTel = openapi.paths['/telemetry'].get.description;
confere('limite por minuto do titular e do convidado (TEL_RATE_OWNER/DEMO_PER_MIN)', [Number((descTel.match(/(\d+) por minuto por\s+titular/) || [])[1]), Number((descTel.match(/(\d+) por minuto por sessão de convidado/) || [])[1])], [intEnvPy(GT, 'TEL_RATE_OWNER_PER_MIN'), intEnvPy(GT, 'TEL_RATE_DEMO_PER_MIN')]);
confere('janela maxima com agg (MAX_AGG_WINDOW_SEC)', Number((descTel.match(/`agg=auto` \(no máximo (\d+) dias\)/) || [])[1]), 400 * (/MAX_AGG_WINDOW_SEC\s*=\s*_env_nonneg_int\("MAX_AGG_WINDOW_SEC",\s*400 \* 86400\)/.test(GT) ? 1 : 0));
confere('pontos com agg (AGG_DEFAULT/MAX_POINTS)', (descTel.match(/padrão (\d+), máximo (\d+)\)/) || []).slice(1).map(Number), [intPy(GT, 'AGG_DEFAULT_POINTS'), intPy(GT, 'AGG_MAX_POINTS')]);
confere('fuso do agg (AGG_TZ_MIN/MAX_MINUTES)', [pTel.tz.schema.minimum, pTel.tz.schema.maximum], ['AGG_TZ_MIN_MINUTES', 'AGG_TZ_MAX_MINUTES'].map((n) => Number(pega(GT, new RegExp('^' + n + '\\s*=\\s*(-?\\d+)', 'm'), n)[1])));
confere('agg so aceita auto', pTel.agg.schema.enum, ['auto']);
// tel 5.33.0 / cmd 5.48.0 (ERR-CLASS-01): servico fora = 503 com Retry-After e reason=dependency_unavailable.
confere('503 com Retry-After documentado (ERR-CLASS-01)', [Boolean(openapi.components.responses.Indisponivel.headers['Retry-After']), sch('Erro').properties.reason.examples.includes('dependency_unavailable')], [/"reason":\s*"dependency_unavailable"/.test(GT) && /"Retry-After":\s*str\(DEPENDENCY_RETRY_AFTER_SEC\)/.test(GT), /"reason":\s*"dependency_unavailable"/.test(SC)]);
confere('429 documentado no /telemetry (API-05)', Boolean(openapi.paths['/telemetry'].get.responses['429']), /status_code\s*=\s*429|build_response\(\s*429/.test(GT));

// ---------- 4. MQTT x firmware e AckToFirestore ----------
console.log('MQTT (asyncapi.yaml) x firmware e AckToFirestore');
const prefixo = pega(FWC, /#define AGROSMART_TOPIC_PREFIX "([^"]+)"/, 'AGROSMART_TOPIC_PREFIX')[1];
const topicosFw = ordena([...FWT.matchAll(/"%s\/%s\/([a-z_]+)"/g)].map((m) => prefixo + '/{device_id}/' + m[1]));
confere('topicos MQTT (buildMqttTopics)', ordena(Object.values(asyncapi.channels).map((c) => c.address)), topicosFw);
confere('versao do formato da telemetria (TELEMETRY_SCHEMA_VERSION)', asch('Leitura').properties.sys.properties.schema.const, Number(pega(FWC, /#define TELEMETRY_SCHEMA_VERSION (\d+)/, 'TELEMETRY_SCHEMA_VERSION')[1]));
confere('duracao maxima na estacao (MAX_VALVE_DURATION_S)', asch('Comando').properties.duration.maximum, Number(pega(FWC, /MAX_VALVE_DURATION_S\s*=\s*(\d+)UL/, 'MAX_VALVE_DURATION_S')[1]));
const disposicoes = [...new Set([...pega(ACK, /if event_id:\s*\n\s*_receipt\(([\s\S]*?)\n\s*\)\n/, 'chamada _receipt(...) depois do commit')[1].matchAll(/"([a-z_]+)"/g)].map((m) => m[1]))].sort();
confere('disposicoes do recibo (AckToFirestore)', ordena(asch('Recibo').properties.disposition.enum), disposicoes);
confere('mesmo limite de duracao na API e na estacao', sch('ComandoValvula').properties.duration.maximum, asch('Comando').properties.duration.maximum);

console.log('\nResultado: ' + ok + ' conferencias ok, ' + falhas + ' com erro.');
process.exit(falhas ? 1 : 0);
