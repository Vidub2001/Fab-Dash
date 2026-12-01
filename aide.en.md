## Getting started

| Block | What it does | Good to know |
|---|---|---|
| **GPU status** | Card usage and the **Free the GPUs** button | Unloads the model and stops every GPU service |
| **Services** | Start, stop and open your Docker Compose services | Add them in ⚙ **Settings**; projects found on the machine are suggested there |
| **GPU and machine cards** | Load, VRAM, temperature, power, CPU, RAM, disks, throughput | 2-minute charts, refreshed every second |
| **LLM · llama-swap** | Load, unload and measure (**Bench**) llama-swap models | Leave the URL empty in Settings if you do not use llama-swap |
| **Updates** | Docker image updates, once a week | fab-dash shows the commands, it never runs them |

## Exclusive mode

- On: loading a model first stops the GPU services, and starting a GPU service unloads the model.
- Off: nothing is stopped, it is up to you to check that there is enough VRAM.
- A service counts as a GPU service when **GPU (exclusive mode)** is ticked in its settings.

## Good practice

- Every action is confirmed with a second click (4 s to confirm).
- One action at a time; **Cancel** interrupts it.
- Each service's logs are in the **Logs** tab.
- This text is the `aide.en.md` file: create an `aide.md` next to `index.html` to write your own help (it is re-read each time the tab opens).
