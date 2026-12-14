"""Mutaciones del código nuevo de 4.2.1: cada una rompe UNA cosa a propósito; las pruebas deben ponerse en rojo.
Uso: python mutar_421.py unit|motor|plataforma|ui [filtro_de_nombre]"""
import os, shutil, subprocess, sys, tempfile, glob
SRC = "/home/claude/UnificadorPDF_4"
PRUEBAS = f"{SRC}/pruebas_recuperacion"
UNIT = ["test_almacen", "test_fallos_y_politica", "test_privacidad", "test_censura_respaldos", "test_condiciones",
        "test_escala_almacen", "test_enganche_motor", "test_escala_pantalla", "test_refuerzos_mutaciones"]
R, M, P, U, PR = "recuperacion_pdf.py", "motor_pdf.py", "plataforma.py", "unificador_pdf.py", "pestana_recientes.py"
# (nombre, archivo, patrón, reemplazo, módulos de prueba)
MUT = {"unit": [
 ("fallos: sin agrupar el mismo archivo", R, "ya = self._fallos.pop(clave, None)", "ya = None"),
 ("fallos: sin tope", R, "while len(self._fallos) > MAX_FALLOS_RECORDADOS:", "while False:"),
 ("fallos: total no cuenta", R, "                self._fallos_total += 1\n", "                pass\n"),
 ("fallos: orden al revés", R, "reversed(list(self._fallos.values()))", "list(self._fallos.values())"),
 ("fallos: marcar visto ignora tipo", R, 'if tipo is None or f["tipo"] == tipo:', "if True:"),
 ("fallos: resolver no hace nada", R, '                f["accion"] = accion', "                pass"),
 ("fallos: olvidar no reinicia total", R, "            self._fallos.clear()\n            self._fallos_total = 0", "            self._fallos.clear()"),
 ("fallos: ya visto vuelve a avisar", R, "visto=False, veces=ya[\"veces\"] + 1", "visto=ya.get(\"visto\", False), veces=ya[\"veces\"] + 1"),
 ("privacidad: carpeta 0755", R, "os.makedirs(ruta, mode=0o700, exist_ok=True)", "os.makedirs(ruta, mode=0o755, exist_ok=True)"),
 ("privacidad: no corrige carpeta abierta", R, "if POSIX and _modo(ruta) not in (None, 0o700):", "if False:"),
 ("privacidad: archivo nuevo 0644", R, "os.O_TRUNC | getattr(os, \"O_BINARY\", 0), 0o600)", "os.O_TRUNC | getattr(os, \"O_BINARY\", 0), 0o644)"),
 ("privacidad: proteger no hace nada", R, "if actual is None or os.path.islink(nombre) or actual == esperado:", "if True:"),
 ("privacidad: proteger sigue enlaces", R, "if actual is None or os.path.islink(nombre) or actual == esperado:", "if actual is None or actual == esperado:"),
 ("privacidad: proteger archivos a 0644", R, "(os.path.join(raiz, a), 0o600, \"archivos\")", "(os.path.join(raiz, a), 0o644, \"archivos\")"),
 ("privacidad: temporal reciente se borra", R, "                    if os.path.getmtime(ruta) >= limite:\n                        continue\n                    if os.path.isdir", "                    if False:\n                        continue\n                    if os.path.isdir"),
 ("privacidad: temporal externo reciente se borra", R, "                        if os.path.getmtime(ruta) >= limite:\n                            quedan.append(ruta)\n                            continue", "                        if False:\n                            quedan.append(ruta)\n                            continue"),
 ("privacidad: diario puede borrar cualquier archivo", R, "and os.path.basename(ruta).startswith(_PREFIJO_RESTAURANDO)\n                and ruta.endswith(\".tmp\"))", "and ruta.endswith(\".tmp\"))"),
 ("privacidad: diario puede borrar cualquier extensión", R, "and ruta.endswith(\".tmp\"))", ")"),
 ("privacidad: mantenimiento sin proteger", R, "corregidos = self.proteger()", "corregidos = {\"carpetas\": 0, \"archivos\": 0}"),
 ("privacidad: mantenimiento sin temporales", R, "dentro = self.limpiar_temporales()[\"borrados\"]", "dentro = 0"),
 ("privacidad: red no detectada", R, "if _es_ruta_de_red(self.carpeta):", "if False:"),
 ("privacidad: nube no detectada", R, "if any(p.startswith(n) for p in partes for n in NOMBRES_DE_NUBE):", "if False:"),
 ("privacidad: variable de entorno no avisa", R, "if forzada and _clave(forzada) == _clave(self.carpeta):", "if False:"),
 ("privacidad: permisos abiertos no se cuentan", R, "if actual is not None and not os.path.islink(nombre) and actual != esperado:", "if False:"),
 ("privacidad: rutas sin trabajos", R, " | \\\n                {_clave(t[\"ruta\"]) for t in self.trabajos()}", ""),
 ("privacidad: rutas sin recientes", R, "rutas = {_clave(d[\"ruta\"]) for d in self._leer_recientes()} | ", "rutas = "),
 ("privacidad: no menciona que no cifra", R, "El programa no cifra las copias", "Las copias están protegidas"),
 ("borrar todo: deja recientes", R, 'for nombre in ("recientes.json", "temporales_externos.json"):', 'for nombre in ("temporales_externos.json",):'),
 ("borrar todo: deja el diario", R, 'for nombre in ("recientes.json", "temporales_externos.json"):', 'for nombre in ("recientes.json",):'),
 ("borrar todo: deja el trabajo", R, "            if os.path.isdir(carpeta_trabajo):\n                for n in os.listdir(carpeta_trabajo):", "            if False:\n                for n in os.listdir(carpeta_trabajo):"),
 ("borrar todo: deja las copias", R, "            self.vaciar_versiones()\n            for nombre in", "            for nombre in"),
 ("borrar todo: deja los avisos", R, "            self.olvidar_fallos()\n        return cuenta", "        return cuenta"),
 ("borrar todo: borra los ajustes", R, '("recientes.json", "temporales_externos.json"):', '("recientes.json", "temporales_externos.json", "ajustes.json"):'),
 ("censura: se pierde la fecha de la marca", R, '                if "anterior_a_censura" in meta:\n                    continue', "                if False:\n                    continue"),
 ("censura: borra todas, no solo las marcadas", R, 'if solo_anteriores_a_censura and "anterior_a_censura" not in meta:', "if False:"),
 ("censura: no marca nada", R, "                nuevo = dict(meta, anterior_a_censura=ahora, censura_motivo=str(operacion))", "                nuevo = dict(meta)"),
 ("censura: auditoría sin normalizar", R, "norm = [self._normalizar_busqueda(c) for c in candidatos]", "norm = candidatos"),
 ("censura: auditoría sin trabajo sin guardar", R, "            if self._contiene(ruta_slot, textos):", "            if False:"),
 ("censura: auditoría sin temporales", R, "os.path.isfile(ruta_tmp) and self._contiene(ruta_tmp, textos):", "os.path.isfile(ruta_tmp) and False:"),
 ("censura: auditoría sin copias", R, "            if self._contiene(os.path.join(self._carpeta_version(meta[\"id\"]), \"archivo\"), textos):", "            if False:"),
 ("censura: auditoría ignora el archivo pedido", R, "if ruta is not None and ruta_slot != self._ranura(ruta):", "if False:"),
 ("censura: auditoría sin leer el texto del PDF", R, "candidatos.append(\" \".join(p.get_text() for p in doc))", "candidatos.append(\"\")"),
 ("condiciones: límite mayor al total sin aviso", R, "if aj[\"max_mb_archivo\"] > aj[\"max_mb_total\"]:", "if False:"),
 ("condiciones: copias apagadas sin aviso", R, "        if aj[\"copias\"]:\n            c.append({\"id\": \"copias\", \"nivel\": \"ok\"", "        if True:\n            c.append({\"id\": \"copias\", \"nivel\": \"ok\""),
 ("condiciones: detener no se explica", R, '"detener": ("ok", "Si no se puede guardar la copia de la versión anterior, la operación se detiene y el archivo "', '"detener": ("ok", "Si no se puede guardar la copia de la versión anterior, la operación continúa y el archivo "'),
 ("condiciones: recientes apagados", R, "else \"No se recuerdan los documentos recientes (puedes activarlo en Ajustes).\")})", "else \"Se recuerdan los últimos documentos.\")})"),
 ("condiciones: no dice que es local", R, "Todo se guarda solo en esta computadora; nunca se envía por la red", "Todo se guarda en esta computadora y se envía por la red"),
 ("condiciones: censura sin aviso", R, "Censurar y Tapar nunca guardan copia de lo que ocultan.", "Censurar y Tapar guardan copia."),
 ("recientes: tamaño siempre None", R, "\"tamano\": tam, \"respaldable\": None if tam is None else tam <= limite", "\"tamano\": None, \"respaldable\": None"),
 ("recientes: respaldable sin comparar", R, "None if tam is None else tam <= limite", "None if tam is None else True"),
 ("recientes: límite en bytes mal", R, "limite = aj[\"max_mb_archivo\"] * MB\n        for d in", "limite = aj[\"max_mb_archivo\"]\n        for d in"),
 ("ajustes: política inválida aceptada", R, "salida[clave] = valor if isinstance(valor, str) and valor in VALORES_SI_FALLA else defecto", "salida[clave] = valor if isinstance(valor, str) else defecto"),
 ("restaurar: archivo nuevo 0600", R, "os.O_EXCL | getattr(os, \"O_BINARY\", 0), 0o666)", "os.O_EXCL | getattr(os, \"O_BINARY\", 0), 0o600)"),
 ("restaurar: no conserva los permisos del original", R, "                    shutil.copymode(destino, tmp)", "                    pass"),
 ("restaurar: temporal sin apuntar en el diario", R, "        self._apuntar_temporal(tmp)\n        sobrante = tmp", "        sobrante = tmp"),
 ("restaurar: temporal no se suelta del diario", R, "            self._soltar_temporal(tmp)\n\n    def restaurar", "            pass\n\n    def restaurar"),
 ("restaurar: no aplica ninguna política", R, "                self._aplicar_politica_tras_guardar(respaldo)\n            except OSError as e:\n                self.ultimo_error = f\"No se pudo aplicar el límite de copias: {e}\"\n        return destino", "                pass\n            except OSError as e:\n                self.ultimo_error = f\"x {e}\"\n        return destino"),
 ("restaurar: no protege la copia del actual", R, "                self._aplicar_politica_tras_guardar(respaldo)\n            except OSError", "                self._aplicar_politica_tras_guardar(dict(respaldo, id=\"x\"))\n            except OSError"),
 ("restaurar: vuelve a limpiar todo", R, "                self._aplicar_politica_tras_guardar(respaldo)\n            except OSError", "                self.limpiar(protegida=respaldo[\"id\"])\n            except OSError"),
 ("guardar_version: no registra el fallo", R, "        if codigo in (\"grande\", \"error\"):\n            self.registrar_fallo(\"copia\", ruta, codigo, texto)", "        if False:\n            self.registrar_fallo(\"copia\", ruta, codigo, texto)"),
 ("guardar_trabajo: no registra el fallo", R, "            self.registrar_fallo(\"trabajo\", ruta, \"error\", self.ultimo_error)\n            return False", "            return False"),
 ("limpiar: sin ordenar por antigüedad", R, "for m in reversed(restantes):                 # las más antiguas primero", "for m in restantes:"),
 ("limpiar: no recuerda el uso", R, "                self._uso_estimado = uso\n", "                self._uso_estimado = None\n"),
 ], "motor": [
 ("política: detener ignorada", M, '    if politica == "detener":\n        raise CopiaPreviaNoGuardada', "    if False:\n        raise CopiaPreviaNoGuardada"),
 ("política: siempre detener", M, '    if politica == "detener":\n        raise CopiaPreviaNoGuardada', "    if True:\n        raise CopiaPreviaNoGuardada"),
 ("política: error leyendo ajustes detiene", M, '    except Exception:\n        politica = "continuar"', '    except Exception:\n        politica = "detener"'),
 ("política: preguntar sin respuesta continúa", M, '            politica = "detener"\n            preguntar = getattr', '            politica = "continuar"\n            preguntar = getattr'),
 ("política: error al preguntar continúa", M, '                except Exception:\n                    politica = "detener"             # sin respuesta', '                except Exception:\n                    politica = "continuar"             # sin respuesta'),
 ("política: respuesta sin recordar", M, "                _CONTEXTO_COPIA.decision = politica  # vale para el resto de esta operación", "                pass"),
 ("política: respuesta invertida", M, 'politica = "continuar" if preguntar(nombre, detalle) == "continuar" else "detener"', 'politica = "detener" if preguntar(nombre, detalle) == "continuar" else "continuar"'),
 ("política: resolución invertida", M, '"detenido" if politica == "detener" else "continuo"', '"continuo" if politica == "detener" else "detenido"'),
 ("política: no resuelve el fallo", M, '            almacen.resolver_fallo("copia", destino, "detenido" if politica == "detener" else "continuo")', "            pass"),
 ("política: sin aviso al continuar", M, '            trabajo.log(_texto_sin_copia(nombre, detalle, False), "aviso")', "            pass"),
 ("política: error raro sin registrar", M, '                almacen.registrar_fallo("copia", destino, "error", detalle)', "                pass"),
 ("política: error raro se traga el aviso", M, '        detalle = f"No se pudo guardar la copia de seguridad ({type(e).__name__})."', '        detalle = ""'),
 ("política: detener deja el temporal", M, "    except CopiaPreviaNoGuardada:\n        try:\n            os.remove(tmp)", "    except CopiaPreviaNoGuardada:\n        try:\n            pass"),
 ("política: copia grande sin aviso (códigos)", M, 'if meta is not None or almacen.ultimo_codigo not in ("grande", "error"):', "if True:"),
 ("censura: no marca las copias previas", M, "previas = almacen.marcar_anteriores_a_censura(destino, operacion)", "previas = []"),
 ("censura: no registra el aviso", M, '        almacen.registrar_fallo("censura", destino, "respaldos_previos", texto, cantidad=n)', "        pass"),
 ("censura: no avisa en el registro", M, '            trabajo.log("⚠ " + texto, "aviso")', "            pass"),
 ("censura: no audita el contenido", M, "k = len(almacen.auditar_contenido(terminos, ruta=destino)[\"copias\"])", "k = 0"),
 ("censura: no cuenta cantidad", M, 'texto, cantidad=n)', "texto, cantidad=0)"),
 ("censura: aviso dentro de una copia previa", M, 'if getattr(_CONTEXTO_COPIA, "previa", False):\n        return\n    try:\n        import recuperacion_pdf\n        almacen = recuperacion_pdf.almacen()\n        previas', 'if False:\n        return\n    try:\n        import recuperacion_pdf\n        almacen = recuperacion_pdf.almacen()\n        previas'),
 ], "plataforma": [
 ("escala: sin tope inferior", P, "return max(1.0, min(3.0, round(e, 2)))", "return min(3.0, round(e, 2))"),
 ("escala: sin tope superior", P, "return max(1.0, min(3.0, round(e, 2)))", "return max(1.0, round(e, 2))"),
 ("escala: sin redondear", P, "return max(1.0, min(3.0, round(e, 2)))", "return max(1.0, min(3.0, e))"),
 ("escala: NaN", P, "    if not e == e:                                   # NaN\n        return 1.0\n", ""),
 ("escala: error devuelve otra cosa", P, "    except Exception:\n        return 1.0\n    if not e", "    except Exception:\n        return 2.0\n    if not e"),
 ("geometría: ancho sin escala", P, "ancho = min(round(1240 * e),", "ancho = min(1240,"),
 ("geometría: alto sin escala", P, "alto = min(round(860 * e),", "alto = min(860,"),
 ("geometría: mínimo ancho sin escala", P, "min_ancho = min(round(900 * e), ancho)", "min_ancho = min(900, ancho)"),
 ("geometría: mínimo alto sin escala", P, "min_alto = min(round(600 * e), alto)", "min_alto = min(600, alto)"),
 ("geometría: mínimo mayor que la ventana", P, "min_ancho = min(round(900 * e), ancho)", "min_ancho = round(900 * e)"),
 ("geometría: tapa la barra de tareas", P, "tope_alto = max(300, pantalla_h - 60)", "tope_alto = pantalla_h"),
 ("geometría: se sale de la pantalla", P, "ancho = min(round(1240 * e), max(round(940 * e), int(pantalla_w * 0.85)), pantalla_w)", "ancho = min(round(1240 * e), max(round(940 * e), int(pantalla_w * 0.85)))"),
 ("geometría: ventana en una esquina", P, "\"x\": int(max(0, (pantalla_w - ancho) // 2))", "\"x\": 0"),
 ("pestañas: elige siempre el primero", P, "        if medir(n) <= disponible:\n            return n", "        if True:\n            return n"),
 ("pestañas: elige siempre el último", P, "        if medir(n) <= disponible:\n            return n", "        if False:\n            return n"),
 ("pestañas: compara mal", P, "        if medir(n) <= disponible:\n            return n", "        if medir(n) < disponible // 2:\n            return n"),
 ("pestañas: corto no quita número", P, "    if not corto:\n        return texto", "    if True:\n        return texto"),
 ("pestañas: último nivel no es corto", P, '{"padx": 3, "pady": 4, "puntos": 9, "corto": True}', '{"padx": 3, "pady": 4, "puntos": 9, "corto": False}'),
 ("pestañas: niveles sin compactar", P, '{"padx": 3, "pady": 4, "puntos": 9, "corto": True}', '{"padx": 11, "pady": 5, "puntos": 10, "corto": True}'),
 ], "ui": [
 ("Desplazable: nunca muestra la barra", PR, "            if necesita:\n                self.barra.grid()", "            if necesita:\n                pass", ["test_escala_gui"]),
 ("Desplazable: nunca oculta la barra", PR, "                self.barra.grid_remove()\n                self.lienzo.yview_moveto(0)", "                pass", ["test_maquetacion_gui"]),
 ("Desplazable: contenido no se estira", PR, "alto = max(visible, pedido)", "alto = pedido", ["test_maquetacion_gui"]),
 ("Desplazable: sin vigilante", PR, "        self._ventana_principal = self.lienzo.winfo_toplevel()\n        self._ventana_principal.after(300, self._vigilar)\n", "        self._ventana_principal = self.lienzo.winfo_toplevel()\n", ["test_maquetacion_gui"]),
 ("Desplazable: sin reajustar", PR, "        if not self._pendiente and self._vivo:\n            self._pendiente = True", "        if False:\n            self._pendiente = True", ["test_escala_gui", "test_ajustes_gui"]),
 ("Desplazable: región de scroll no cambia", PR, "        self.lienzo.configure(scrollregion=(0, 0, ancho, alto))", "        pass", ["test_escala_gui"]),
 ("maquetación: sin ancho fijo inicial", PR, 'window=self.cuerpo, anchor="nw", width=900)', 'window=self.cuerpo, anchor="nw")', ["test_maquetacion_gui"]),
 ("maquetación: el ancho no sigue al lienzo", PR, "            self.lienzo.itemconfigure(self._ventana, width=e.width)\n        self._ajustar()", "            pass\n        self._ajustar()", ["test_maquetacion_gui"]),
 ("texto: sin comparar con el ancho actual", PR, 'if nuevo == estado["actual"]:', "if False:", ["test_maquetacion_gui"]),
 ("texto: sin disyuntor", PR, ">= 3:\n                # Disyuntor", ">= 10 ** 9:\n                # Disyuntor", ["test_maquetacion_gui"]),
 ("Desplazable: tareas en el widget hijo", PR, "self._ventana_principal = self.lienzo.winfo_toplevel()", "self._ventana_principal = self.lienzo", ["test_maquetacion_gui"]),
 ("Desplazable: sin guarda de destrucción", PR, "if not self._vivo or getattr(self, \"_dentro\", False):", "if getattr(self, \"_dentro\", False):", ["test_maquetacion_gui"]),
 ("paneles cerrados se arman", PR, "        if marco_c.winfo_manager():\n            etiqueta_c", "        if True:\n            etiqueta_c", ["test_refresco_gui"]),
 ("panel abierto no se refresca", PR, "        if marco_p.winfo_manager():\n            etiqueta_p", "        if False:\n            etiqueta_p", ["test_refresco_gui", "test_ajustes_gui"]),
 ("panel no se arma al abrirlo", PR, "            marco_p.grid()                          # primero se muestra: solo se arman los paneles que están abiertos\n            self._refrescar_paneles()", "            marco_p.grid()", ["test_ajustes_gui"]),
 ("refrescar lee dos veces", PR, "self._documentos(todas)", "self._documentos()", ["test_refresco_gui"]),
 ("ajustes: siempre limpia", PR, 'if any(nuevos[k] < antes[k] for k in ("max_versiones", "dias", "max_mb_total")):', "if True:", ["test_refresco_gui"]),
 ("ajustes: nunca limpia", PR, 'if any(nuevos[k] < antes[k] for k in ("max_versiones", "dias", "max_mb_total")):', "if False:", ["test_refresco_gui", "test_recientes_gui"]),
 ("ajustes: sube limite y limpia mal", PR, 'nuevos[k] < antes[k] for k', 'nuevos[k] > antes[k] for k', ["test_refresco_gui", "test_recientes_gui"]),
 ("ajustes: política no se guarda", PR, '"si_falla_copia": self.var_si_falla.get()}', '"si_falla_copia": "continuar"}', ["test_ajustes_gui"]),
 ("ajustes: límite por documento no se guarda", PR, '("max_mb_total", self.var_mb),\n                           ("max_mb_archivo", self.var_mb_archivo)):', '("max_mb_total", self.var_mb)):', ["test_ajustes_gui"]),
 ("lista: no marca lo que pasa del límite", PR, "if d.get(\"respaldable\") is False:", "if False:", ["test_ajustes_gui"]),
 ("lista: marca todo", PR, "if d.get(\"respaldable\") is False:", "if True:", ["test_ajustes_gui"]),
 ("borrar todo: sin confirmar", PR, "        if not self.app.confirmar(\n                \"¿Borrar TODOS los datos de recuperación", "        if False and not self.app.confirmar(\n                \"¿Borrar TODOS los datos de recuperación", ["test_ajustes_gui"]),
 ("borrar todo: no borra", PR, "            al.borrar_todo()\n        except OSError as e:\n            self.app.mensaje(f\"No se pudo borrar todo", "            pass\n        except OSError as e:\n            self.app.mensaje(f\"No se pudo borrar todo", ["test_ajustes_gui"]),
 ("avisos: no se muestran", PR, "        if texto:\n            self.marco_avisos.grid()", "        if False:\n            self.marco_avisos.grid()", ["test_avisos_gui"]),
 ("avisos: sin límite de líneas", PR, "for f in fallos[:4]]", "for f in fallos]", ["test_avisos_gui"]),
 ("avisos: detenido se explica como guardado", PR, '        if f["accion"] == "detenido":\n            return f"«{n}»: no se guardó,', '        if False:\n            return f"«{n}»: no se guardó,', ["test_avisos_gui"]),
 ("escala: filas sin escalar", U, "rowheight=self.px(26)", "rowheight=26", ["test_escala_gui"]),
 ("escala: px no escala", U, "return int(round(n * self.escala))", "return int(n)", ["test_escala_gui"]),
 ("escala: mínimo de ventana fijo", U, 'r.minsize(g["min_ancho"], g["min_alto"])', "r.minsize(900, 600)", ["test_escala_gui"]),
 ("escala: tamaño inicial fijo", U, "r.geometry(f\"{g['ancho']}x{g['alto']}+{g['x']}+{g['y']}\")", "r.geometry('1240x860+0+0')", ["test_escala_gui"]),
 ("escala: pestañas no se compactan", U, "nivel = _plataforma.elegir_nivel_pestanas(disponible, self._ancho_pestanas)", "nivel = 0", ["test_escala_gui"]),
 ("escala: pestañas siempre cortas", U, "nivel = _plataforma.elegir_nivel_pestanas(disponible, self._ancho_pestanas)", "nivel = 3", ["test_escala_gui"]),
 ("escala: pestañas sin cambiar el texto", U, "                self.cuaderno.tab(i, text=_plataforma.texto_de_pestana(texto, corto))", "                pass", ["test_escala_gui"]),
 ("escala: pestañas sin cambiar el relleno", U, "ttk.Style().configure(\"TNotebook.Tab\", padding=(self.px(n[\"padx\"]), self.px(n[\"pady\"])),", "ttk.Style().configure(\"TNotebook.Tab\", padding=(11, 5),", ["test_escala_gui"]),
 ("escala: encabezado sin acortar", U, "        for texto in self.SUBTITULOS:\n            if not texto or letra.measure(texto) <= disponible:", "        for texto in self.SUBTITULOS[:1]:\n            if not texto or letra.measure(texto) <= disponible:", ["test_escala_gui"]),
 ("escala: encabezado nunca cambia", U, "                if self.lbl_subtitulo.cget(\"text\") != texto:\n                    self.lbl_subtitulo.configure(text=texto)", "                pass", ["test_escala_gui"]),
 ("escala: encabezado sin escuchar", U, "        cab.bind(\"<Configure>\", self._ajustar_encabezado)", "        pass", ["test_escala_gui"]),
 ("escala: pestañas sin escuchar", U, '        self.cuaderno.bind("<Configure>", self._ajustar_pestanas)', "        pass", ["test_escala_gui"]),
 ("arranque: sin mantenimiento", U, "threading.Thread(target=self._mantenimiento_de_recuperacion, daemon=True).start()", "pass", ["test_recientes_gui"]),
 ("arranque: mantenimiento en el hilo principal bloquea", U, "threading.Thread(target=self._mantenimiento_de_recuperacion, daemon=True).start()", "self._mantenimiento_de_recuperacion()", ["test_recientes_gui"]),
 ("aviso copia: también los detenidos", U, "seguidos = [f for f in nuevos if f[\"accion\"] != \"detenido\"]", "seguidos = nuevos", ["test_avisos_gui"]),
 ("aviso copia: no avisa", U, "            if not seguidos:\n                return", "            return", ["test_avisos_gui"]),
 ("aviso copia: sin límite de líneas", U, "for f in seguidos[:6]]", "for f in seguidos]", ["test_avisos_gui"]),
 ("aviso copia: no marca como visto", U, "            al.marcar_fallos_vistos(\"copia\")", "            pass", ["test_avisos_gui"]),
 ("censura: borra todas las copias", U, "n = al.borrar_versiones_de(f[\"ruta\"], solo_anteriores_a_censura=True)", "n = al.borrar_versiones_de(f[\"ruta\"], solo_anteriores_a_censura=False)", ["test_avisos_gui"]),
 ("censura: borra sin preguntar", U, "        if not messagebox.askyesno(\n                APP_NOMBRE, f\"«{f['nombre']}» quedó censurado", "        if False and not messagebox.askyesno(\n                APP_NOMBRE, f\"«{f['nombre']}» quedó censurado", ["test_avisos_gui"]),
 ("censura: no ofrece borrar", U, "            for f in censuras:\n                self._ofrecer_borrar_copias_previas(al, f)", "            pass", ["test_avisos_gui"]),
 ("censura: sí a la pregunta invertido", U, "        if not messagebox.askyesno(\n                APP_NOMBRE, f\"«{f['nombre']}» quedó censurado", "        if messagebox.askyesno(\n                APP_NOMBRE, f\"«{f['nombre']}» quedó censurado", ["test_avisos_gui"]),
 ("trabajo: avisa en cada cambio", U, "        if f is None or clave in ya:", "        if f is None:", ["test_avisos_gui"]),
 ("trabajo: no avisa", U, "        if f is None or clave in ya:", "        if True:", ["test_avisos_gui"]),
 ("trabajo: no recuerda que avisó", U, "        ya.add(clave)\n", "", ["test_avisos_gui"]),
 ("trabajo: sin aviso al fallar", U, "            if not al.guardar_trabajo(ruta, ediciones, pagina) and ediciones:\n                self._avisar_trabajo_sin_guardar(al, ruta)", "            al.guardar_trabajo(ruta, ediciones, pagina)", ["test_avisos_gui"]),
 ("pregunta: sin respuesta continúa", U, 'respuesta, listo = {"valor": "detener"}, threading.Event()', 'respuesta, listo = {"valor": "continuar"}, threading.Event()', ["test_avisos_gui"]),
 ("pregunta: respuesta invertida", U, '            respuesta["valor"] = "continuar" if continuar else "detener"', '            respuesta["valor"] = "detener" if continuar else "continuar"', ["test_avisos_gui"]),
 ("pregunta: no despierta al trabajo", U, "        finally:\n            listo.set()", "        finally:\n            pass", ["test_avisos_gui"]),
]}

def correr(grupo, filtro=None):
    vivos, malos = [], []
    ya = os.environ.get("MUT_YA", "")
    for fila in MUT[grupo]:
        nombre, arch, a, b = fila[:4]
        modulos = fila[4] if len(fila) > 4 else (["test_escala_pantalla"] if grupo == "plataforma" else UNIT)
        if filtro and filtro not in nombre:
            continue
        orig = open(f"{SRC}/{arch}", encoding="utf-8").read()
        if orig.count(a) != 1:
            print(f"?? {nombre}: patrón {orig.count(a)} veces", flush=True); malos.append(nombre); continue
        d = tempfile.mkdtemp(prefix="mut421_")
        for f in glob.glob(f"{SRC}/*.py") + glob.glob(f"{SRC}/*.png") + glob.glob(f"{SRC}/*.ico"):
            shutil.copy(f, d)
        open(f"{d}/{arch}", "w", encoding="utf-8").write(orig.replace(a, b))
        env = dict(os.environ, UNIFICADOR_CODIGO=d, HOME=tempfile.mkdtemp(), DISPLAY=":77", PYTHONDONTWRITEBYTECODE="1")
        try:
            r = subprocess.run(["/tmp/v128/bin/python", "-W", "error", "-m", "unittest", *modulos], capture_output=True, text=True,
                               env=env, cwd=PRUEBAS, timeout=900)
            matado = r.returncode != 0
            cola = (r.stderr.strip().splitlines() or [""])[-1][:110]
            primero = next((l for l in r.stderr.splitlines() if l.startswith(("FAIL:", "ERROR:"))), "")[:90]
        except subprocess.TimeoutExpired:
            matado, cola, primero = True, "tiempo agotado (cuenta como detectado: se colgó)", ""
        print(("MATADO " if matado else "VIVO   ") + nombre + "  -> " + (primero or cola), flush=True)
        if not matado:
            vivos.append(nombre)
        shutil.rmtree(d, True)
    print(f"[{grupo}] vivos ({len(vivos)}):", vivos, "| patrones malos:", malos, flush=True)

if __name__ == "__main__":
    correr(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
