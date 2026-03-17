from flask import Flask, jsonify, request

import solution


app = Flask(__name__)


@app.get("/get_alerts")
def get_alerts():
    sample_dir = request.args.get("sample_dir", "sample_data")
    _, _, alerts = solution.run(sample_dir=sample_dir)
    return jsonify(alerts)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)

