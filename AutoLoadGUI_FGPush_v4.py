import math
import serial
import time as tim
import pandas as pd
import matplotlib.pyplot as plt
from datetime import date, time, datetime
import PySimpleGUI as sg
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import serial.tools.list_ports
from fpdf import FPDF
import socket

sg.theme('SystemDefault1')
ports = serial.tools.list_ports.comports()
readCommand = b'\xAA\x04\x91\x00\x00\x40\x00\x40\x05\x00\x00\x30\x75\xB8\x0B\x00\x00\x02\x00\x00\x00\x00\x00\x00\x00\x2E'
commandPC = b'\xAA\x04\x92\x02\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x42'
commandON = b'\xAA\x04\x92\x03\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x43'
commandOFF = b'\xAA\x04\x92\x02\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x42'


def readData(sock, replies):
    ser.flushInput()
    ser.flushOutput()
    ser.write(readCommand)
    data = ser.read(26)

    sock.sendall(b"get\n")
    line = replies.readline()
    temperature = float(line)

    datahex = data.hex()
    bytelist = [datahex[i:i+2] for i in range(0, len(datahex), 2)]
    current = int(bytelist[4] + bytelist[3], 16) / 1000
    voltage = int(bytelist[8] + bytelist[7] + bytelist[6] + bytelist[5], 16) / 1000
    power = voltage * current

    return (current, voltage, power, temperature)


def writeCurrent(current):
    ser.flushInput()
    ser.flushOutput()
    setCommand = bytearray(b'\xAA\x04\x90\x30\x75\xB8\x0B\x04\x01')
    hexSet = current.to_bytes(2, 'little')
    setCommand.extend(hexSet)
    endCommand = bytearray(b'\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00')
    setCommand.extend(endCommand)
    checksum = int(hex(sum(setCommand))[-2:], 16)
    setCommand.append(checksum)
    ser.write(setCommand)


def wait_bus_stop(t_anchor, base_s=0.0925, step_s=0.010):
    #ta funkcja walczy stara sie niwelowac zaburzenia w pomiarze zwiazane z oscylacja natezania swiatla z halogenow zasilanym pradem z czestotliwoscia 50hz
    elapsed = tim.perf_counter() - t_anchor
    if elapsed <= base_s:
        target = base_s
    else:
        n_stops = math.ceil((elapsed - base_s) / step_s)
        target = base_s + n_stops * step_s

    deadline = t_anchor + target
    rem = deadline - tim.perf_counter()
    if rem > 0.005:  # 5 ms zapasu na spin-lock chroni przed spóźnieniem sleep() w Windows
        tim.sleep(rem - 0.004)
    while tim.perf_counter() < deadline:
        pass
    return deadline


def estimate_times(mppt_points_str, prad_max_str, skok_str):
    tick_s = 13 * 0.0925  # 1 odczyt na straty + 12 do średniej
    try:
        n_mppt = max(int(mppt_points_str), 0) + 1
        t_mppt = float(n_mppt * tick_s)
    except ValueError:
        t_mppt = float('nan')

    try:
        p_max = int(prad_max_str)
        step = int(skok_str)
        if step <= 0 or p_max < 0:
            t_char = float('nan')
        else:
            n_char = len(range(0, p_max + 1, step)) + len(range(p_max, 1, -step))
            t_char = float(n_char * tick_s)
    except ValueError:
        t_char = float('nan')

    return t_mppt, t_char


def read_avg(sock1, replies1, t0, n=12):
    """Średnia z n odczytów (12 x 92,5 ms = 1,11 s, czyli okres tętnienia)."""
    readData(sock1, replies1)  # na straty po zmianie prądu
    t0 = wait_bus_stop(t0)
    start = t0
    odczyty = []
    for _ in range(n):
        odczyty.append(readData(sock1, replies1))
        t0 = wait_bus_stop(t0)
    print(f"okno: {t0 - start:.3f}s")  # ma być ok. 1.110
    I, V, T = (sum(r[k] for r in odczyty) / n for k in (0, 1, 3))
    return I, V, T, t0


def get_Characteristics(data):
    df = pd.DataFrame(data, columns=['prad', 'napiecie', 'power', 'setcurrent'])
    fig, ax1 = plt.subplots()
    ax1.plot(df["napiecie"], df["prad"], color="red")
    ax1.set_ylabel("Prąd [A]", color="red")
    ax2 = ax1.twinx()
    ax2.plot(df["napiecie"], df["power"], color="blue")
    ax2.set_ylabel("Moc [W]", color="blue")
    ax1.set_xlabel("Napiecie [V]")
    fig.savefig('test.png', bbox_inches='tight')
    return fig


def get_P_T_Plot(data):
    fig, ax = plt.subplots()
    punkty = data[data["mpp"] == 1]
    ax.plot(punkty["temperature"], punkty["power"], color="green", marker=".")
    ax.set_xlabel("Temperatura [°C]")
    ax.set_ylabel("Moc [W]")
    ax.set_title("Moc w funkcji temperatury (MPPT)")
    fig.savefig('test_pt.png', bbox_inches='tight')
    return fig


def measure(startCurrent, endCurrent, stepSize, sock1, replies1):
    """Pomiar charakterystyki I-U / P-U na siatce 92,5 ms + n*10 ms."""
    data = []
    startTime = tim.perf_counter()
    t0 = startTime

    # sweep_currents = list(range(startCurrent, endCurrent + 1, stepSize)) + \
    #                  list(range(endCurrent, startCurrent + 1, -stepSize))
    sweep_currents = list(range(startCurrent, endCurrent + 1, stepSize))
    

    for i in sweep_currents:
        writeCurrent(i)
        I, V, T, t0 = read_avg(sock1, replies1, t0)
        row = (I, V, I * V, T, i)
        data.append(row)
        print(row)

    writeCurrent(0)
    measureTime = tim.perf_counter() - startTime
    print(f"Czas pomiaru: {measureTime:.2f}s")
    temp = pd.DataFrame(data, columns=['prad', 'napiecie', 'power', 'temperature', 'setcurrent'])
    return temp, measureTime


def measure_mppt(startCurrent, stepSize, nPoints, sock1, replies1):
    """
    Dwuetapowe P&O na siatce 92,5 ms + n*10 ms:
      1. Szybkie podejście dużym krokiem = 10 * stepSize [mA] (np. 300 mA dla skoku 30 mA).
      2. Po przekroczeniu szczytu stałe przełączenie na mały krok = stepSize [mA] (np. 30 mA)
         i śledzenie dryfu Pmpp(T) wraz ze wzrostem temperatury.
    """
    data = []
    startTime = tim.perf_counter()
    t0 = startTime

    fine_step = max(int(stepSize), 1)
    fast_step = 10 * fine_step
    setI = max(int(startCurrent), 200)
    locked_fine = False

    def measure_point(target_ma):
        nonlocal t0
        writeCurrent(target_ma)
        I, V, T, t0 = read_avg(sock1, replies1, t0)
        P = I * V
        row = [I, V, P, T, target_ma, 0]  # ostatnie pole: mpp
        data.append(row)
        print(row)
        return I, P

    prevSet = setI
    _, prevP = measure_point(setI)
    setI += fast_step

    for _ in range(nPoints):
        I, P = measure_point(setI)

        # Zabezpieczenie przed nasyceniem na Isc
        if (setI / 1000.0 - I) > 0.25 and setI > 300:
            locked_fine = True
            prevSet, prevP = setI, P
            setI = max(int(round(I * 1000)) - fine_step, 150)
            continue

        dP = P - prevP
        dSet = setI - prevSet
        prevSet, prevP = setI, P

        if not locked_fine and dP < 0:
            locked_fine = True

        direction = 1 if (dP >= 0) == (dSet >= 0) else -1
        # zmiana kierunku po małym kroku: poprzedni punkt był w MPP
        if abs(dSet) == fine_step and direction * dSet < 0:
            data[-2][5] = 1
        step_mag = fine_step if locked_fine else fast_step
        setI = max(setI + direction * step_mag, 150)

    writeCurrent(0)
    measureTime = tim.perf_counter() - startTime
    print(f"Czas pomiaru: {measureTime:.2f}s")
    temp = pd.DataFrame(data, columns=['prad', 'napiecie', 'power', 'temperature', 'setcurrent', 'mpp'])
    return temp, measureTime


def save_csv(data, title):
    df = pd.DataFrame(data)  # w trybie MPPT zawiera też kolumnę mpp
    now = datetime.now()
    date_time = now.strftime("%m_%d_%Y %H-%M-%S")
    df.to_csv("Wyniki/" + title + date_time + ".csv", index=False)


def get_params(data):
    powerData = list(data["power"])
    MPPTPower = max(powerData)
    MPPTIndex = powerData.index(MPPTPower)
    MPPTVoltage = data["napiecie"][MPPTIndex]
    MPPTCurrent = data["prad"][MPPTIndex]
    MPPTTemperature = data["temperature"][MPPTIndex]
    Voc = data["napiecie"].max()
    Isc = data["prad"].max()  # największy zmierzony prąd
    return MPPTPower, MPPTVoltage, MPPTCurrent, MPPTTemperature, Voc, Isc


def caluclate_efficiency(pole, liczba_ogniw, natezenie_swiatla, moc_mppt, mppt_temp, power_temp_coef=-0.0029):
    sprawnosc = (moc_mppt / (natezenie_swiatla * pole * liczba_ogniw)) * 1000000
    sprawnosc_25 = sprawnosc * (((25 - mppt_temp) * power_temp_coef) + 1)
    return sprawnosc, sprawnosc_25


def draw_figure(canvas, figure):
    figure_canvas_agg = FigureCanvasTkAgg(figure, canvas)
    figure_canvas_agg.draw()
    figure_canvas_agg.get_tk_widget().pack(side="top", fill="both", expand=1)
    return figure_canvas_agg


DEFAULT_MPPT_POINTS = "150"
DEFAULT_PRAD_MAX = "6000"
DEFAULT_SKOK = "60"
t_mppt_init, t_char_init = estimate_times(DEFAULT_MPPT_POINTS, DEFAULT_PRAD_MAX, DEFAULT_SKOK)

logo_column = [[sg.Image('AGH.png', size=(80, 80))]]

layout2 = [[sg.Text('COM:'), sg.Combo(ports, key='com', size=(10, 1))],
           [sg.Button('Start charakterystyki', size=(16, 1)), sg.Button('Start MPPT', size=(10, 1))],
           [sg.InputText(size=(18, 1), key='-TITLE-', default_text="Tytul")],
           [sg.Button('Zapisz jako CSV', size=(16, 1))],
           [sg.Button('Generuj raport PDF', size=(16, 1))]]

layout3 = [[sg.Text('Parametry ogniwa:')],
           [sg.Text("Pole ogniwa[cm2]:")],
           [sg.Text("Liczba ogniw:")],
           [sg.Text("")]]
inputs_3 = [[sg.Text('')],
            [sg.InputText(size=(10, 1), key='-POLE_OGNIWA-', default_text="153")],
            [sg.InputText(size=(10, 1), key='-LICZBA_OGNIW-', default_text="2")],
            [sg.Text("")]]

layout4 = [[sg.Text('Parametry pomiaru:')],
           [sg.Text("Prąd maksymalny [mA]:")],
           [sg.Text("Skok [mA]:")],
           [sg.Text("Natężenie [W/m^2]:")]]
inputs_4 = [[sg.Text('')],
            [sg.InputText(size=(10, 1), key='-PRAD_MAX-', default_text=DEFAULT_PRAD_MAX, enable_events=True)],
            [sg.InputText(size=(10, 1), key='-SKOK-', default_text=DEFAULT_SKOK, enable_events=True)],
            [sg.InputText(size=(10, 1), key='-NATEZENIE-', default_text="1000")]]

layout_main = [[sg.Text("Liczba punktów w trybie MPPT:"),
                sg.InputText(size=(8, 1), key='-MPPT_POINTS-', default_text=DEFAULT_MPPT_POINTS, enable_events=True),
                sg.Text(f"Przewidywana długość pomiaru MPPT: {t_mppt_init:.1f}s   |   Przewidywana długość pomiaru charakterystyki: {t_char_init:.1f}s", key='-EST_TIME-')],
               [sg.Column(logo_column, justification="left"), sg.VSeperator(), sg.Column(layout2), sg.VSeperator(), sg.Column(layout3), sg.Column(inputs_3), sg.VSeperator(), sg.Column(layout4), sg.Column(inputs_4)],
               [sg.Canvas(size=(500, 500), key="-CANVAS-")],
               [sg.Text("Parametry modułu", justification='left')],
               [sg.Text("Sprawnosc=", justification='left'), sg.Text("", size=(0, 1), key='OUTPUT')],
               [sg.Text("", size=(0, 1), key='MPPT')],
               [sg.Text("", size=(0, 1), key='VOC-ISC')],
               [sg.Text("Czas pomiaru: ", justification='left'), sg.Text("", size=(0, 1), key='M_TIME')],
               [sg.Button('Przełącz wykres', size=(15, 1))]]


def main():
    data = None
    last_mode = None  # 'char' lub 'mppt'

    fig_char = None
    fig_eff = None
    showing = 'char'

    PI_HOST = "rasfil.local"
    PORT = 65432

    empty_df = pd.DataFrame(columns=["prad", "napiecie", "power", "setcurrent"])
    answer = get_Characteristics(empty_df)

    window = sg.Window("Badanie ogniw fotowoltaicznych ver 2.0", layout_main, location=(0, 0), finalize=True, element_justification="center")
    fig_agg = draw_figure(window["-CANVAS-"].TKCanvas, answer)

    with socket.create_connection((PI_HOST, PORT)) as sock, sock.makefile() as replies:
        print(f"połączono do: {PI_HOST}:{PORT}")
        while True:
            event, values = window.read()

            if event in ('-MPPT_POINTS-', '-PRAD_MAX-', '-SKOK-'):
                t_mppt, t_char = estimate_times(values['-MPPT_POINTS-'], values['-PRAD_MAX-'], values['-SKOK-'])
                window['-EST_TIME-'].update(
                    f"Przewidywana długość pomiaru MPPT: {t_mppt:.1f}s     Przewidywana długość pomiaru charakterystyki: {t_char:.1f}s"
                )

            if event == 'Start charakterystyki':
                global ser
                try:
                    ser
                except NameError:
                    ser = serial.Serial(values["com"].device, 9600)

                ser.write(commandPC)
                tim.sleep(0.1)
                ser.write(commandON)

                data, measureTime = measure(0, int(values["-PRAD_MAX-"]), int(values["-SKOK-"]), sock, replies)
                last_mode = 'char'
                answer = get_Characteristics(data)
                fig_agg.get_tk_widget().forget()
                fig_agg = draw_figure(window["-CANVAS-"].TKCanvas, answer)

                fig_char = answer
                fig_eff = None
                showing = 'char'

                MPPTPower, MPPTVoltage, MPPTCurrent, MPPTTemperature, Voc, Isc = get_params(data)
                window['MPPT'].update(f"Pmpp = {MPPTPower:.2f}W, Vmpp = {MPPTVoltage:.2f}V, Impp = {MPPTCurrent:.2f}A, Tmmp = {MPPTTemperature:.2f} °C")

                efficiency, efficiency_25 = caluclate_efficiency(float(values["-POLE_OGNIWA-"]), float(values["-LICZBA_OGNIW-"]), float(values["-NATEZENIE-"]), MPPTPower, MPPTTemperature)
                window['OUTPUT'].update(f'{efficiency:.2f}% (w 25C estymowane {efficiency_25:.2f}%)')
                window['M_TIME'].update(f'{measureTime:.0f}s')
                window["VOC-ISC"].update(f"Voc = {Voc:.2f}V Isc = {Isc:.2f}A")

                window.refresh()

            if event == 'Start MPPT':
                try:
                    ser
                except NameError:
                    ser = serial.Serial(values["com"].device, 9600)

                ser.write(commandPC)
                tim.sleep(0.1)
                ser.write(commandON)

                pole = float(values["-POLE_OGNIWA-"])
                liczba_ogniw = float(values["-LICZBA_OGNIW-"])
                natezenie = float(values["-NATEZENIE-"])
                nPoints = int(values["-MPPT_POINTS-"])

                data, measureTime = measure_mppt(0, int(values["-SKOK-"]), nPoints, sock, replies)
                last_mode = 'mppt'

                fig_char = get_Characteristics(data)
                fig_eff = get_P_T_Plot(data)
                showing = 'char'
                fig_agg.get_tk_widget().forget()
                fig_agg = draw_figure(window["-CANVAS-"].TKCanvas, fig_char)

                MPPTPower, MPPTVoltage, MPPTCurrent, MPPTTemperature, Voc, Isc = get_params(data)
                window['MPPT'].update(f"Pmpp = {MPPTPower:.2f}W, Vmpp = {MPPTVoltage:.2f}V, Impp = {MPPTCurrent:.2f}A, Tmmp = {MPPTTemperature:.2f} °C")

                efficiency, efficiency_25 = caluclate_efficiency(pole, liczba_ogniw, natezenie, MPPTPower, MPPTTemperature)
                window['OUTPUT'].update(f'{efficiency:.2f}% (w 25C estymowane {efficiency_25:.2f}%)')
                window['M_TIME'].update(f'{measureTime:.0f}s')
                window["VOC-ISC"].update("Tryb MPPT: Voc/Isc niedostepne")

                window.refresh()

            if event == 'Przełącz wykres':
                if fig_eff is None:
                    sg.popup("Wykres P(T) jest dostepny po pomiarze w trybie MPPT")
                    continue
                if showing == 'char':
                    showing = 'eff'
                    new_fig = fig_eff
                else:
                    showing = 'char'
                    new_fig = fig_char
                fig_agg.get_tk_widget().forget()
                fig_agg = draw_figure(window["-CANVAS-"].TKCanvas, new_fig)
                window.refresh()

            if event == 'Generuj raport PDF':
                if data is None:
                    sg.popup("wykonaj pomiar")
                    continue

                pdf = FPDF(format='A4')
                pdf.add_page()

                pdf.set_xy(20, 15)
                pdf.set_font("Arial", "B", 14)
                mode_label = "TRYB MPPT" if last_mode == 'mppt' else "CHARAKTERYSTYKA I-U / P-U"
                pdf.cell(0, txt=f"RAPORT Z POMIARU MODULU PV ({mode_label}) - AGH SOLAR PLANE")

                pdf.set_xy(20, 23)
                pdf.set_font("Arial", "", 11)
                pdf.cell(0, txt=f"Tytul pomiaru: {values['-TITLE-']}")

                # Wykresy: w trybie MPPT oba obok siebie, w trybie charakterystyki jeden duży
                if fig_eff is not None:
                    pdf.image("test.png", x=15, y=32, w=88, h=66)
                    pdf.image("test_pt.png", x=107, y=32, w=88, h=66)
                    y_params = 108
                else:
                    pdf.image("test.png", x=25, y=32, w=160, h=115)
                    y_params = 155

                # Lewa kolumna: wszystkie wyniki wyświetlane na ekranie
                pdf.set_xy(20, y_params)
                pdf.set_font("Arial", "B", 12)
                pdf.cell(0, txt="Parametry modulu (wyniki):")

                pdf.set_font("Arial", "", 11)
                pdf.set_xy(20, y_params + 8)
                pdf.cell(0, txt=f"Pmpp = {MPPTPower:.2f} W")
                pdf.set_xy(20, y_params + 15)
                pdf.cell(0, txt=f"Vmpp = {MPPTVoltage:.2f} V")
                pdf.set_xy(20, y_params + 22)
                pdf.cell(0, txt=f"Impp = {MPPTCurrent:.2f} A")
                pdf.set_xy(20, y_params + 29)
                pdf.cell(0, txt=f"Tmpp = {MPPTTemperature:.2f} C")

                if last_mode == 'char':
                    pdf.set_xy(20, y_params + 36)
                    pdf.cell(0, txt=f"Voc = {Voc:.2f} V")
                    pdf.set_xy(20, y_params + 43)
                    pdf.cell(0, txt=f"Isc = {Isc:.2f} A")
                else:
                    pdf.set_xy(20, y_params + 36)
                    pdf.cell(0, txt="Voc / Isc: niedostepne (tryb MPPT)")

                pdf.set_xy(20, y_params + 52)
                pdf.set_font("Arial", "B", 11)
                pdf.cell(0, txt=f"Sprawnosc = {efficiency:.2f}%")
                pdf.set_xy(20, y_params + 59)
                pdf.set_font("Arial", "", 11)
                pdf.cell(0, txt=f"Sprawnosc estymowana w 25 C = {efficiency_25:.2f}%")
                pdf.set_xy(20, y_params + 66)
                pdf.cell(0, txt=f"Czas trwania pomiaru = {measureTime:.2f} s")

                # Prawa kolumna: warunki i nastawy pomiaru
                pdf.set_xy(115, y_params)
                pdf.set_font("Arial", "B", 12)
                pdf.cell(0, txt="Warunki i nastawy pomiaru:")

                pdf.set_font("Arial", "", 11)
                pdf.set_xy(115, y_params + 8)
                pdf.cell(0, txt=f"Natezenie swiatla = {values['-NATEZENIE-']} W/m2")
                pdf.set_xy(115, y_params + 15)
                pdf.cell(0, txt=f"Pole ogniwa = {values['-POLE_OGNIWA-']} cm2")
                pdf.set_xy(115, y_params + 22)
                pdf.cell(0, txt=f"Liczba ogniw = {values['-LICZBA_OGNIW-']}")
                pdf.set_xy(115, y_params + 29)
                pdf.cell(0, txt=f"Prad maksymalny = {values['-PRAD_MAX-']} mA")
                pdf.set_xy(115, y_params + 36)
                pdf.cell(0, txt=f"Skok = {values['-SKOK-']} mA")
                if last_mode == 'mppt':
                    pdf.set_xy(115, y_params + 43)
                    pdf.cell(0, txt=f"Liczba punktow MPPT = {values['-MPPT_POINTS-']}")

                now = datetime.now()
                date_time = now.strftime("%m_%d_%Y %H-%M-%S")
                title = values["-TITLE-"]
                pdf.output("PDF/" + title + date_time + '.pdf', 'F')
                sg.popup("Zapisano raport PDF!")

            if event == 'Zapisz jako CSV':
                if data is None:
                    sg.popup("wykonaj pomiar")
                    continue

                title = values["-TITLE-"]
                save_csv(data, title)
                sg.popup("Zapisano plik CSV!")

            elif event == sg.WIN_CLOSED:
                window.close()
                break


main()