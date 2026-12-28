# 27. Build the image once and run it everywhere

Status: accepted, 28 December 2026

**Decision:** the image that was tested after a merge is also the image that runs. `make start-published` downloads it, and the server in AWS does the same. The image is made for two kinds of processor: Intel or AMD, and ARM.

**Why:** until now every merge published an image, and nobody used it. The server in AWS downloaded the code and built its own image. That is slower, and what runs there is not exactly what was tested.

**Why two processors:** the published image was only for Intel and AMD. Our server in AWS and newer Macs have an ARM processor, so they could not use it.

**How:** the same steps run on two computers of GitHub at the same time, one for each processor. Each one builds the image, starts everything and tests it. Only when both have passed do the two images get one name. Docker then downloads the right one by itself.

**Other option:** build both images on one computer that imitates the other processor. That is one job less, but slow, and the ARM image would never run on a real ARM processor before we publish it.

**What we measured:** in a trial run, the job for ARM took 2 minutes 22 seconds and the one for Intel 3 minutes 44 seconds. Before, there was only the second one, so a merge does not take longer.

**What stays the same:**

- `make start` still builds the image from the files in the folder. That is what you want while you change the code.
- A branch has no published image. Then the server in AWS builds its own, as before.
- The code is still needed next to the image, for the settings of the services, the views in Postgres and the first training. Both must come from the same commit, so `make start-published` asks for the image of exactly that commit.
