// combined_script.js (Updated Version)

document.addEventListener('DOMContentLoaded', () => {

    // ##########################################
    // ATTENDANCE CAMERA LOGIC
    // ##########################################

    const video = document.getElementById('video');
    const statusDiv = document.getElementById('status');
    const overlayCanvas = document.getElementById('overlayCanvas');
    const context = overlayCanvas.getContext('2d');
    const captureCanvas = document.createElement('canvas');

    const endpoint = document.title.includes('IN') ? '/mark_in' : '/mark_out';

    let isProcessing = false;
    let lastMarked = 0;   // cooldown timer

    const initialStatusText =
        document.title.includes('IN')
            ? 'Ready to check IN.'
            : 'Ready to check OUT.';

    statusDiv.textContent = initialStatusText;

    // START WEBCAM
    navigator.mediaDevices.getUserMedia({ video: true })
        .then(stream => {

            video.srcObject = stream;
            video.play();

            video.onloadeddata = () => {

                overlayCanvas.width = video.videoWidth;
                overlayCanvas.height = video.videoHeight;

                setInterval(markAttendance, 1500);

            };
        })
        .catch(err => {

            console.error(err);
            statusDiv.textContent =
                "Error: Camera access denied.";

        });


    function markAttendance() {

        const now = Date.now();

        // COOLDOWN PROTECTION
        if (now - lastMarked < 10000) return;

        if (isProcessing || video.readyState !== video.HAVE_ENOUGH_DATA)
            return;

        isProcessing = true;

        captureCanvas.width = video.videoWidth;
        captureCanvas.height = video.videoHeight;

        captureCanvas
            .getContext('2d')
            .drawImage(video, 0, 0);

        captureCanvas.toBlob(blob => {

            const formData = new FormData();
            formData.append('image', blob, 'capture.jpg');

            fetch(`http://127.0.0.1:5000${endpoint}`, {
                method: 'POST',
                body: formData
            })

                .then(response => response.json())

                .then(data => {

                    context.clearRect(
                        0,
                        0,
                        overlayCanvas.width,
                        overlayCanvas.height
                    );

                    if (data.box_color === "green") {

                        statusDiv.textContent =
                            `${data.name} (${data.reg_no}) - ${data.message} 
Confidence: ${data.confidence.toFixed(2)}`;

                        lastMarked = Date.now();

                    } else {

                        statusDiv.textContent = data.message;

                    }

                })

                .catch(error => {

                    console.error(error);
                    statusDiv.textContent =
                        "Server connection error.";

                })

                .finally(() => {

                    setTimeout(() => {
                        isProcessing = false;
                    }, 500);

                });

        }, 'image/jpeg');

    }



    // ##########################################
    // ATTENDANCE HISTORY SEARCH
    // ##########################################

    const searchBtn = document.getElementById('searchBtn');
    const regNoInput = document.getElementById('regNoInput');
    const resultsContainer = document.getElementById('resultsContainer');

    searchBtn.addEventListener('click', fetchHistory);

    regNoInput.addEventListener('keypress', (event) => {

        if (event.key === 'Enter')
            fetchHistory();

    });


    function fetchHistory() {

        const regNo = regNoInput
            .value
            .trim()
            .toLowerCase();   // normalize

        if (!regNo) {

            alert('Please enter a registration number.');
            return;

        }

        resultsContainer.innerHTML = "<p>Loading...</p>";

        fetch(`/get_history/${regNo}`)

            .then(response => response.json())

            .then(data => {

                displayResults(data.history);

            })

            .catch(error => {

                console.error(error);
                resultsContainer.innerHTML =
                    "<p style='color:red'>Error fetching data</p>";

            });

    }



    function displayResults(data) {

        if (!data || data.length === 0) {

            resultsContainer.innerHTML =
                "<p>No attendance records found.</p>";

            return;

        }

        const studentName = data[0].name;

        let tableHTML = `
        <h3>History for ${studentName} (${data[0].reg_no})</h3>
        <table class="history-table">
        <thead>
        <tr>
        <th>Date</th>
        <th>Time</th>
        <th>Status</th>
        <th>Mode</th>
        </tr>
        </thead>
        <tbody>
        `;

        data.forEach(record => {

            tableHTML += `
            <tr>
            <td>${record.date}</td>
            <td>${record.time}</td>
            <td class="status-${record.type}">
            ${record.type.toUpperCase()}
            </td>
            <td>${record.mode}</td>
            </tr>
            `;

        });

        tableHTML += "</tbody></table>";

        resultsContainer.innerHTML = tableHTML;

    }

});