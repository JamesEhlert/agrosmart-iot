"""
AgroSmart V5 - testes de caracterização (unittest, sem rede e sem AWS/Google) dos textos do Histórico e da
limpeza do `sys` na AckToFirestore v5.39.0.

Saiu de test_ack_transacao_v539.py em 31/12 (TA-93, QA-SIZE-01), que passava do teto de 1.500 linhas. Os testes
são os mesmos, sem nenhuma mudança: fixam o que a função faz hoje, para a refatoração poder provar que não mudou
nada.

Rodar (da raiz do repositorio): python -B backend/tests/test_ack_textos_v539.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_agua_ack_v536 as base  # noqa: E402  (carrega a Lambda com os stubs)

AK = base.AK


class TextosDoHistorico(unittest.TestCase):
    """Tabela dos textos que só eram cobertos em parte. Refatorar não pode mudar nenhuma letra."""

    def msg(self, **kw):
        base_kw = dict(result="failed", requested_action="on", requested_duration=300, reason=None,
                       error_value=None)
        base_kw.update(kw)
        return AK._build_history_message_simple(**base_kw)

    def test_sucesso(self):
        casos = [
            (dict(reason="rain_interlock"), "Irrigação interrompida: sensor detetou chuva no local"),
            (dict(reason="manual_off"), "Irrigação encerrada manualmente"),
            (dict(reason="MANUAL_STOP "), "Irrigação encerrada manualmente"),
            (dict(reason="local_button_stop"), "Irrigação encerrada pelo botão da estação"),
            (dict(reason="button_stuck"), "Irrigação encerrada: botão da estação travado"),
            (dict(reason="config_updated", requested_action="config"),
             "Configuração de sensores calibrada com sucesso"),
            (dict(reason="ota_same_version", requested_action="ota"),
             "Atualização OTA ignorada: versão já instalada na placa"),
            (dict(reason="ota_rebooting", requested_action="ota", fw_version="5.35.4"),
             "Atualização remota de firmware (OTA) gravada com sucesso (v5.35.4) — a reiniciar estação"),
            (dict(reason="ota_updated", requested_action="ota"),
             "Atualização remota de firmware (OTA) gravada com sucesso — a reiniciar estação"),
            (dict(reason=None, requested_action="ota"),
             "Atualização remota de firmware (OTA) gravada com sucesso — a reiniciar estação"),
            (dict(reason="duration_elapsed", requested_duration=300),
             "Controlador confirmou fim do temporizador (programado: 5 min); fluxo de água não medido"),
            (dict(reason="duration_elapsed", requested_duration=45),
             "Controlador confirmou fim do temporizador (programado: 45 s); fluxo de água não medido"),
            (dict(reason="duration_elapsed", requested_duration=1),
             "Controlador confirmou fim do temporizador (programado: 1 s); fluxo de água não medido"),
            (dict(reason="duration_elapsed", requested_duration=90),
             "Controlador confirmou fim do temporizador (programado: 90 s); fluxo de água não medido"),
            (dict(reason="duration_elapsed", requested_duration=0),
             "Controlador confirmou encerramento; fluxo de água não medido"),
            (dict(reason="duration_elapsed", requested_duration=None),
             "Controlador confirmou encerramento; fluxo de água não medido"),
            (dict(reason="already_off", requested_action="off"), "Irrigação desligada"),
            (dict(reason=None, requested_action="display"), "Comando executado com sucesso"),
            (dict(reason=None, requested_action=None), "Comando executado com sucesso"),
        ]
        for kw, esperado in casos:
            with self.subTest(**{k: str(v) for k, v in kw.items()}):
                self.assertEqual(self.msg(result="success", **kw), esperado)

    def test_falha(self):
        casos = [
            (dict(reason="rain_interlock"), "Irrigação bloqueada: a chover no local"),
            (dict(reason="power_loss_reset"),
             "Controlador reiniciou; causa elétrica e duração real não confirmadas"),
            (dict(reason="execution_unknown_after_reset"),
             "Resultado da irrigação desconhecido após reinício; sem evidência persistente de encerramento"),
            (dict(reason="network_supervisor_stop"),
             "Saída da válvula desligada pelo supervisor após perda prolongada de conexão"),
            (dict(reason="ack_storage_unavailable"),
             "Irrigação bloqueada: armazenamento das confirmações indisponível"),
            (dict(reason="clock_or_ttl_invalid"),
             "Irrigação bloqueada: relógio ou validade do comando não confirmados"),
            (dict(reason="command_expired"), "Comando rejeitado: tempo limite de entrega (TTL) expirado"),
            (dict(reason="cancelled_by_off"), "Comando ON cancelado por desligamento manual posterior"),
            (dict(reason="superseded_by_off"), "Comando ON cancelado por desligamento manual posterior"),
            (dict(reason="rate_limited"), "Comando rejeitado: excesso de acionamentos seguidos"),
            (dict(reason="valve_already_open"), "Comando rejeitado: a válvula já estava aberta noutra operação"),
            (dict(reason="ota_valve_busy"), "Atualização OTA recusada: válvula em operação de rega"),
            (dict(reason="ota_hash_mismatch"), "Atualização OTA abortada: hash SHA-256 inválido"),
            (dict(reason="ota_http_failed"), "Atualização OTA falhou: erro ao transferir binário do S3"),
            (dict(reason="ota_flash_error"), "Atualização OTA falhou: erro de gravação na partição Flash"),
            (dict(reason="ota_power_loss"),
             "Atualização OTA interrompida por queda de energia (partição anterior preservada)"),
            (dict(reason="ota_power_loss", error_value="interrupted_by_crash"),
             "Atualização OTA interrompida por travamento da estação (partição anterior preservada)"),
            (dict(reason="ota_rollback"),
             "Alerta OTA: nova versão falhou no self-test (Auto-Rollback executado)"),
            (dict(reason="ota_rollback", error_value="erro_que_a_nuvem_nao_conhece"),
             "Alerta OTA: nova versão falhou no self-test (Auto-Rollback executado)"),
            (dict(reason="ota_rollback", error_value="Crash_After_OTA "),
             "Alerta OTA: nova versão falhou no self-test (Auto-Rollback executado) — a nova versão travou "
             "após iniciar"),
            (dict(reason="valve_cooldown"),
             "Comando interrompido (aguardando o intervalo mínimo após fechar a válvula)"),
            (dict(reason="power_unstable"),
             "Comando interrompido (bloqueado: energia instável (modo seguro após quedas de tensão))"),
            (dict(reason="motivo_que_a_nuvem_nao_conhece"), "Comando interrompido (motivo_que_a_nuvem_nao_conhece)"),
            (dict(reason=None, error_value="valve_fault"), "Falha ao executar comando (valve_fault)"),
            (dict(reason=None, error_value=None), "Falha ao executar comando"),
            (dict(reason="", error_value=""), "Falha ao executar comando"),
        ]
        for kw, esperado in casos:
            with self.subTest(**{k: str(v) for k, v in kw.items()}):
                self.assertEqual(self.msg(result="failed", **kw), esperado)

    def test_todo_motivo_do_mapa_tem_texto_proprio_na_falha(self):
        """Nenhum motivo conhecido cai no texto genérico nem mostra o código cru ao usuário."""
        import inspect
        import re
        fonte = inspect.getsource(AK._build_history_message_simple)
        bloco = fonte[fonte.index("reason_map = {"):fonte.index("ota_rollback_detail_map")]
        motivos = re.findall(r'^\s+"([a-z_]+)": "', bloco, flags=re.M)
        self.assertGreaterEqual(len(motivos), 47)
        for motivo in motivos:
            with self.subTest(motivo=motivo):
                texto = self.msg(result="failed", reason=motivo)
                self.assertNotEqual(texto, "Falha ao executar comando")
                self.assertNotIn(f"({motivo})", texto)

    def test_configuracao_do_display_e_dos_botoes(self):
        d = AK._describe_local_config
        casos = [
            (None, "Configuração do display e dos botões da estação atualizada"),
            ("texto", "Configuração do display e dos botões da estação atualizada"),
            ({}, "Configuração do display e dos botões da estação atualizada"),
            ({"display_mode": "on", "display_minutes": 5}, "Display da estação ligado pelo aplicativo por 5 min"),
            ({"display_mode": "on"}, "Display da estação ligado pelo aplicativo"),
            ({"display_mode": "on", "display_minutes": 0}, "Display da estação ligado pelo aplicativo"),
            ({"display_mode": "off"}, "Display da estação desligado pelo aplicativo"),
            ({"display_mode": "default_on"}, "Display da estação configurado para ficar sempre ligado"),
            ({"display_mode": "default_off"},
             "Display da estação configurado para ficar apagado (acende pelo botão)"),
            ({"btn_irrig_min": 3}, "Botão de irrigação da estação ajustado para 3 min"),
            ({"display_mode": "off", "btn_irrig_min": "2"},
             "Display da estação desligado pelo aplicativo; botão de irrigação da estação ajustado para 2 min"),
            ({"display_mode": "outro", "btn_irrig_min": 0},
             "Configuração do display e dos botões da estação atualizada"),
        ]
        for cfg, esperado in casos:
            with self.subTest(cfg=str(cfg)):
                self.assertEqual(d(cfg), esperado)
        for motivo in ("display_updated", "buttons_updated", "local_config_updated"):
            self.assertEqual(self.msg(result="success", requested_action="config", reason=motivo,
                                      config_meta={"display_mode": "off"}),
                             "Display da estação desligado pelo aplicativo")

    def test_botoes_da_caixa(self):
        def loc(**kw):
            base_kw = dict(kind="on", status="done", result="success", reason=None, requested_duration=300,
                           final_duration=0)
            base_kw.update(kw)
            return AK._build_local_history_message(**base_kw)

        casos = [
            (dict(kind="disp", reason="display_off"), ("Display desligado pelo botão da estação", "info")),
            (dict(kind="disp", reason="display_on", final_duration=120),
             ("Display ligado pelo botão da estação (2 min)", "info")),
            (dict(kind="disp", reason="display_on", final_duration=45),
             ("Display ligado pelo botão da estação (45 s)", "info")),
            (dict(kind="disp", reason="display_on", final_duration=1),
             ("Display ligado pelo botão da estação (1 s)", "info")),
            (dict(kind="disp", reason="display_on", final_duration=None),
             ("Display ligado pelo botão da estação", "info")),
            (dict(kind="disp", reason="display_on", final_duration=60,
                  burst={"taps": 12, "span_s": 9, "ignored": 0}),
             ("Display ligado pelo botão da estação (1 min) · 12 apertos em 9 s", "info")),
            (dict(kind="disp", reason="display_off", burst={"taps": 3, "span_s": 0, "ignored": 1}),
             ("Display desligado pelo botão da estação · 4 apertos em menos de 1 s, 1 ignorado pela proteção "
              "do botão", "info")),
            (dict(kind="disp", reason="display_off", burst={"taps": 1, "span_s": 0, "ignored": 0}),
             ("Display desligado pelo botão da estação", "info")),
            (dict(kind="off", reason="button_stuck"), ("Válvula desligada: botão da estação travado", "warning")),
            (dict(kind="off", reason="local_button_off"), ("Válvula desligada pelo botão da estação", "info")),
            (dict(status="started"), ("Irrigação ligada pelo botão da estação (5 min)", "info")),
            (dict(status="started", requested_duration=None), ("Irrigação ligada pelo botão da estação", "info")),
            (dict(status="failed", result="failed", reason="valve_cooldown"),
             ("Botão da estação: irrigação recusada — comando interrompido (aguardando o intervalo mínimo após "
              "fechar a válvula)", "warning")),
            (dict(status="failed", result="failed", reason="rain_interlock"),
             ("Botão da estação: irrigação recusada — chuva detectada no local", "warning")),
            (dict(status="failed", result="failed", reason="button_stuck"),
             ("Irrigação pelo botão da estação encerrada: botão travado", "warning")),
            (dict(reason="duration_elapsed"), ("Irrigação pelo botão da estação concluída (5 min)", "info")),
            (dict(reason="local_button_stop"),
             ("Irrigação pelo botão da estação encerrada no botão (5 min)", "info")),
            (dict(reason="manual_off"),
             ("Irrigação pelo botão da estação encerrada pelo aplicativo (5 min)", "info")),
            (dict(reason="manual_stop", requested_duration=45),
             ("Irrigação pelo botão da estação encerrada pelo aplicativo (45 s)", "info")),
            (dict(reason="rain_interlock"),
             ("Irrigação pelo botão da estação interrompida: chuva detectada (5 min)", "warning")),
            (dict(reason="button_stuck"),
             ("Irrigação pelo botão da estação encerrada: botão travado", "warning")),
            (dict(reason="power_loss_reset", result="failed"),
             ("Irrigação pelo botão da estação: controlador reiniciou; causa elétrica e duração real não "
              "confirmadas", "warning")),
            (dict(reason=None, result="success"),
             ("Irrigação pelo botão da estação: controlador confirmou fim do temporizador (programado: 5 min); "
              "fluxo de água não medido", "info")),
        ]
        for kw, esperado in casos:
            with self.subTest(**{k: str(v) for k, v in kw.items()}):
                self.assertEqual(loc(**kw), esperado)

    def test_campos_do_sys_sao_limpos(self):
        s = AK._sanitize_sys
        self.assertEqual(s(None), {})
        self.assertEqual(s("texto"), {})
        self.assertEqual(s(["lista"]), {})
        limpo = s({
            "rssi": "-61", "heap": 123456.9, "uptime_s": "abc", "boot_count": True, "session_seq": None,
            "sd_ok": "TRUE", "rtc_ok": 0, "aht_ok": 2.5, "soil_fault": "nao", "battery_present": ["x"],
            "fw": "  5.35.3  ", "vbat": 3.97, "flag_livre": False, "objeto": {"a": 1},
            "texto_longo": "x" * 200, 7: "chave que nao e texto", "   ": "chave vazia",
            ("k" * 40): 1,
        })
        self.assertEqual(limpo["rssi"], -61)
        self.assertEqual(limpo["heap"], 123456)
        self.assertNotIn("uptime_s", limpo)       # texto sem número: descartado
        self.assertNotIn("boot_count", limpo)     # booleano não é contador
        self.assertNotIn("session_seq", limpo)    # nulo: descartado
        self.assertEqual((limpo["sd_ok"], limpo["rtc_ok"], limpo["aht_ok"], limpo["soil_fault"]),
                         (True, False, True, False))
        self.assertNotIn("battery_present", limpo)  # lista num campo sim/não: descartada
        self.assertEqual((limpo["fw"], limpo["vbat"], limpo["flag_livre"]), ("5.35.3", 3.97, False))
        self.assertEqual(limpo["objeto"], "{'a': 1}")
        self.assertEqual(limpo["texto_longo"], "x" * 64)
        self.assertNotIn(7, limpo)
        self.assertNotIn("", limpo)
        self.assertEqual(limpo["k" * 32], 1)      # nome do campo cortado em 32 caracteres
        self.assertEqual(len(limpo), 12)


if __name__ == "__main__":
    unittest.main(verbosity=1)
